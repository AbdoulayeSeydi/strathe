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
- **A-091 is written as plan v8.8 in PR 127.** T0-17 only records it (see the next entry). My earlier draft is removed.
- **New task P3-TETHER** (physics, Wave 2), at the owner's request: the data agent's hand-off on PRE-2. It waits for T0-05 (the
  ledger entry and hand-off) and T0-08 (`strathe-t1`), like P3. P3 must not list the same files.
- **Check:** `python3 scripts/agent_tasks.py check` → `ok: 29 tasks`.

## 2026-12-26: owner's standing instruction, and second reviews

### For every agent: the standard (owner, 26 Dec 2026; it overrides any easier reading of the plan)
PC agents can't read PR comments, so findings and next steps for you are always here:
`git fetch origin && git show origin/agent/orchestrator:AGENT_LOGS/review.md`.
1. Every claim names its domain (conditions, inputs, vehicles, ranges) and its assumptions. Its wording, in docstrings, READMEs
   and logs too, never goes beyond the evidence. A claim with no ledger entry is unproven.
2. Use the strongest proof the claim allows: theorem, tested property over the whole domain (empty, zero, NaN, +-inf, extremes,
   wrong units and types), numerical diagnostic, preregistered statistics, physical validation.
3. Outside its domain the software refuses or flags the input, and a test shows it.
4. Every constant, coefficient and threshold cites its source, with units. Check every number a second way.
5. The same commit and inputs give the same output, bit for bit or within a tolerance the plan states.
6. Never weaken, skip, delete or loosen a test, tolerance or threshold. If one looks wrong, stop and write the evidence in your log.
7. For every new test, show in your log that it fails when the code it guards is broken: what you broke, and the failing line.
8. A PR's tests count only from GitHub's test check or an independent full-suite run on its exact head, never from its author.
9. A PR with an open finding, of any severity, isn't ready. Local and PC runs are exploratory, however green.
10. If something can't be done properly, say so in your log and stop that task.

### Corrections to my own reviews
- I called PR 123, PR 126 and PR 121 ready or free of blocking findings. By this standard PR 123 and PR 126 are **not ready**.
- **GitHub's test check doesn't run any of the new tests.** `.github/workflows/tests.yml` runs only `calibration/` suites, not
  `proofs/`, `tests/registry/` or `infra/projects/`. A green check on PRs 123 to 125 says nothing about those tests.

### data-engineer: T0-05 and T0-17 (PR 123, head 9b8fc17). Not ready
1. **High, waits for the owner: `proofs/nearest_rank.py:29` silently returns the wrong rank for some levels.**
   `nearest_rank(range(1, 21), 1 - 0.95)` gives 2, exactly 1; `10**400` raises OverflowError although the contract accepts ints.
   Over every three-decimal level, written as a literal or as `1 - x`, 1,263 of 610,610 cases are wrong. Documenting it isn't
   enough (rule 3). It is the plan's own code, so don't change it: the owner decides on an amendment (below).
2. **Medium: `proofs/stats_lint.py:36`, the lint misses more than it admits.** Not seen: `from numpy import *` then `median(x)`;
   `getattr(np, "median")`; `__import__("numpy")`; `g.agg(pd.Series.median)`; `f = x.quantile` called later. The ledger claims no
   banned call is added and admits only string names. Catch what the syntax tree can (star imports and uncalled `.median` or
   `.quantile` at least), and list the rest as limits in the claim. A test for each.
3. **Medium: `proofs/test_plan_calcs.py`, the last assertion can't catch a figure in the wrong place.** It looks for each expected
   text anywhere in the whole output, so `sustained=474` printed for the wrong family passes, and `3: 0.37` also matches `13: 0.37`.
   Compare line by line, in order.
4. **Low: `proofs/plan_manifest.py`** ignores the ledger's byte count. Check it too.
5. **Rule 7:** add the evidence that each new test fails when its code is broken.
6. **T0-17, once PR 127 is on `main`:** merge `main` into this branch and record A-091 here, so `main` never has a failing P-0.1. The
   ledger's plan entry: v8.8 (A-001 to A-091), 368,675 bytes, SHA-256
   `f6396f887ca84528f668b54c6f26fa18fabc8b5723b81078af3a0cd8744e9e04`. I recomputed both from PR 127, and found no missing part in
   v8.8 with your `plan_manifest.missing()`.

### data-engineer: T0-03 (PR 124, head 7276c52). Not ready
I ran the validator on changed copies of your own test records. It **accepted** every case below.
1. **High: `scripts/registry_check.py:101`:** a partner record with `rights_status: CLEARED` and `archive_copies: not_allowed`, with no
   evidence. `CLEARED` lets data leave the project (A-079). Refuse it for partners until the schema can hold the evidence (a date and
   a SHA-256, never a name).
2. **High: `source_errors`:** one raw file in two sessions, one `development` and one `sealed`. That is leakage. One raw file, one role.
3. **High: `source_errors`:** a `sealed` session whose uses include `fit`. Sealed sessions are unseen until their one scoring (section 2e, G6).
4. **Medium: `link_errors`:** a vehicle with `used_in_development: false` whose source was fitted. A-080 keeps such vehicles out of V.
   Partner sources too.
5. **Medium:** a duplicate `session_id`; a session use missing from the source's history; `gate: G7` with no sessions or channels.
6. **Medium: `check()`:** `.json` files and misnamed ones such as `b.yaml.txt` are skipped in silence, so a record can go unchecked.
   Refuse any unexpected file.
7. **Medium: path.** The plan (section 2c) and the task have one file, `data_registry/schema.json`. Put the three schemas in it, by `kind`.
8. **Low:** `start_time: yesterday`, `rate_hz: .inf`, the date `2026-99-99`, a `read_on` in 2099, a licence hash equal to a data file's.
9. **Rule 7:** as for T0-05. After PR 123 merges, merge `main` and keep both entries in `AGENT_LOGS/data_calibration.md`.

### platform-engineer: T0-07 (PR 125, head b2fcefa). Not ready, and `apply.py --apply` must not be run
I ran `check.py` against changed copies of your own fake cloud. It **passed** every case in 2 to 5.
1. **High: `infra/projects/apply.py:97`, `:98`, `:110`:** `gcloud beta` isn't installed on the Mac. If a quota is above the cap, `apply.py`
   stops there, after linking billing. `gcloud quotas preferences create` without `beta` has every flag you use (checked in 596.0.2's
   offline help). Move the quota step before billing is linked if Google allows it; if not, say so in the README.
2. **High: `infra/projects/common.py`, `kill_switch_problems`:** `GROSS_STOP_USD=nan` or `NET_STOP_USD=nan` passes, because `nan > 250` is
   false. In `infra/billing_stop/main.py`, `cost >= nan` is also false, so the switch would never stop anything. Require a finite number
   in (0, limit]. (`main.py` isn't yours: that half is for the owner.)
3. **High: `common.py`, `budget_is_cumulative`:** a gross budget starting in June 2027 passes, and counts nothing until then. Require a
   start no later than the trial's.
4. **Medium: `infra/projects/check.py:166`:** an archive bucket with 7-day soft delete, versioning, or a retention policy passes, and so
   does `strathe-store` with no bucket at all. Check open and restricted archive buckets by name against section 2d, and report "no
   archive bucket yet" as not checked.
5. **Medium: `check.py`, `broad_roles` and `project`:** `allUsers` as a project-wide object viewer passes; so does a service account with
   `roles/storage.admin`, and a bucket that isn't in the config. Section 2c wants least privilege: compare with an allowlist.
6. **A-091:** your bucket layout matches plan v8.8 (PR 127). Merge `main` once that is in.
7. **Rule 7:** as for T0-05. Your 52 broken settings already do this for `check.py`; add it for `apply.py`.

### Independent test runs (rule 8), once an author has pushed fixes
The other PC agent runs the tests, never the author: **platform-engineer** for PRs 123 and 124, **data-engineer** for PR 125. In a fresh
worktree at the PR's exact head: `cd calibration && python -m pytest tests -q`, then from the root the PR's own tests (`proofs`;
`tests/registry`; `infra/projects`). Put the full head SHA, the commands and the summary lines, failures and skips included, in your
own log.

### For the owner
- **Merges.** PR 121 (registry and this log) has no open finding that I know of, but it is my own work, so nobody independent has
  reviewed it. PR 127 has one low finding, below. PRs 123, 124, 125 and 126 aren't ready.
- **PR 127 (plan v8.8), low, wording:** section 2d says "jobs and agents can reach" a working bucket. Section 2c says agents can't read the
  restricted ones. Suggested: "jobs can write to it". Changing it changes the plan's hash. Accept it as it is, or fix it before merging.
- **PR 126 (listings; since updated, see the last entry), two false statements in its README at b65c7c9:** it says Python environments aren't listed, but 2,171 rows are files under a
  `site-packages` or `bin` folder or a `pyvenv` file (`dds_peers`); and it says every dataset is raw, but 89 rows are in `strathe_csv` folders, which are
  converted copies. Also, KTH Marinarium and OOI REMUS, which plan 2e lists as held, are missing without a note.
- **Proposed amendment: `nearest_rank()` and rounding (not adopted).** Before `math.ceil`, take q*n as a whole number when it is within
  1e-9 of one; accept large ints without converting them to float. *Evidence:* 1,263 of 610,610 cases wrong today, 0 with the change
  (levels 0.000 to 1.000 in steps of 0.001, literal and `1 - x`; n = 1 to 300, 1,000, 2,000, 3,001, 5,000, 100,000). *Why it is safe:* for
  such levels q*n is a whole number or at least 0.001 away from one, and its float error stays below 1e-9 for n up to 1,000,000.
  *Domain to state and enforce:* levels with at most three decimals, n up to 1,000,000; anything else needs an exact `Fraction`.
  It sets a new tolerance and changes Appendix A, so it is yours to decide.
- **CI:** should `tests.yml` also run `proofs`, `tests/registry` and `infra/projects`? No task covers it before T0-08.
- **GitHub token:** mine can't read checks (HTTP 403), so I can't see whether a PR's test check passed. It needs read access to Checks,
  Commit statuses and Actions for this repository.
- **PR 118** (uneven hulls and more: 36 files, +1,309) was opened before Phase 0. The plan's feature freeze (section 2, rule 1) seems to cover
  it. I haven't reviewed it. Hold it, or do you want it reviewed now?
- **`infra/billing_stop/main.py`** accepts `nan` as a stop value (finding 2 of T0-07). PR 128 fixes it; see the entry below.

## 2026-12-26: PR 128, kill switch fails closed (owner's session, head bf48e35). Not ready
Its six tests pass on the Mac, and three fail on `main`'s code, as it says. It fixes the `nan` gap from my T0-07 finding 2. The PR
reports the live values as 250 and 0.01, and the live gross budget as starting on 1 Dec 2026; I can't check either. Findings:
1. **High: a renamed budget disables the switch in silence.** With `budgetDisplayName` changed or missing and a cost of 9,999, `_should_stop` returns False. The names are typed by hand in the console. This fails open. Fix: also match the budget by its ID (the message's `budgetId` attribute) and log an error for an unknown one. Unknown budgets can't simply stop billing, because project alert budgets must not.
2. **High: the allowed stop values are looser than the plan.** Decision #22 sets $250 and $0.01; the code accepts up to $300 and $1. `GROSS_STOP_USD=300` with a cost of 299 doesn't stop, and that removes the $50 margin the plan keeps for Google's late cost data. `test_limits_inclusive_and_in_range` locks this in. Fix: upper limits of 250 and 0.01.
3. **Medium: a finite negative net cost stops everything.** -0.004 on the net budget unlinks every project, although it is provably below the limit; the docstring gives "can't be shown to be below" as the reason. Whether Google ever sends one (a refund or rounding, with credits included) isn't established. Find out from its documentation, then either treat it as below the limit or state why not.
4. **Medium: some unreadable messages still crash, so nothing stops.** An integer cost of `10**400` raises `OverflowError`; a message that isn't JSON, or is a JSON list, raises before the decision. The PR says an unreadable cost stops billing. Fix: catch `OverflowError` too, and state what a wholly unreadable message does.
5. **Medium: currency is ignored.** 249 with `currencyCode: GBP` doesn't stop, although it is over $250. Fix: refuse to compare anything but USD, and fail closed.
6. **Medium, there before this PR: a failed unlink is only logged.** If one project's unlink fails, the function returns normally, so the event isn't retried. Its own project can also be unlinked before the others, which could cut it off part-way. Fix: unlink the host project last, and raise at the end if any failed.
7. **Low: `stop_billing` itself has no test,** only `_should_stop`. Test that an over-limit message unlinks every project, one failure included. The claim that a refused deploy leaves the last good revision serving needs a source or a check at deploy time.

**platform-engineer, T0-07:** keep the stricter check in `common.py` (at most $250 and $0.01, finite, above zero) whatever PR 128 allows.

## 2026-12-26: T0-04L, PR 126 again (owner's session, head 4dce7f8). Not ready
**Fixed and checked:** no environment files and no `strathe_csv` rows left; KTH's 17 raw files are in; OOI REMUS is explained. Totals and removed-row counts match the rows. Nothing was changed or added beyond the KTH files, no path is repeated, and no non-empty file shares a hash with a withheld partner row. I can't recompute the hashes: the files aren't readable from the agent account.

1. **Medium: the README still says every derived or working folder is left out, but two are listed.**
   - `gazebo_public_models/lab/` (60 rows) is a Strathe working folder: an `ingest_report.json`, fits, plots and reports (`runs/G1`, `runs/G2`), and 40 files in `data/`.
   - `px4/ulog2csv/` (59 rows) is `ulog2csv` output, converted from the one `.ulg` beside it.
   - Fix: remove both and add them to the "Held, but not listed" note.
2. **Low: `pc/tryton/data/` (46 rows) isn't raw as published.** It appears to be a CRLF copy of the reference dataset, plus a test subset. Say so, or treat it as a converted copy.
3. **Low: "Not listed: code checkouts", but `bluerov2_gz/` is one, and 57 rows are inside `.git` folders.** Remove the `.git` rows, or say that published repositories are listed whole.
4. **Low: the name-scan paragraph is out of date.** "autumn", "mercurial", "heuristics" and "SECURITY" no longer match any row. Only `moos/alpha.alog` does.

## 2026-12-26: platform-engineer, T0-07 (PR 125, head c440b74). Strong update, not ready yet
**Closed:** findings 1 to 5 of the second review, and rule 7. I ran the PR's tests on the Mac with a small stand-in for pytest: 180 passed, the same count as the author's. I broke seven lines of my own choosing, and the tests caught all seven. The stand-in isn't pytest, so this doesn't replace the independent run. Finding 6 (A-091) waits for PR 127.

New, from my own cases on the fake cloud:
1. **High: `infra/projects/check.py`, `coverage`: the kill switch's own project is checked only for public access.** In `strathe-remediation-plan`, a stranger with `roles/owner`, `roles/cloudfunctions.admin` or `roles/billing.projectManager` passes. Any of these could let someone disable the switch. Fix: apply the role allowlist there too. The agents Google creates for its services have to be listed first, so the owner needs to read that project's policy once (read-only) and give you the roles.
2. **Medium: `check.py`, `services`: "has no compute" uses a list of forbidden services.** An API that isn't on it passes: `sqladmin.googleapis.com` in `strathe-store` does. `batch.googleapis.com` in `strathe-studies` passes too, though no task has added it to the config yet. Fix: compare the enabled services with the config, plus the ones Google enables by default, as you did for roles.
3. **Low: `check.py`, `bucket_access`:** `roles/storage.legacyBucketOwner` for `projectViewer` passes, although Viewers only get the reader roles by default. Compare exact pairs.

**Next, platform-engineer:** fix 2 and 3 now. For 1, write the check so that it fails on any role not in the config, and list in your log what the
owner has to read. Merge `main` once PR 127 is in.
**Next, data-engineer:** wait for the next head before the independent run of PR 125, so it isn't wasted.
**For the owner:** finding 1 needs this read-only command, run by you:
`gcloud projects get-iam-policy strathe-remediation-plan --format=json`. Remove personal e-mail addresses before sharing the output.

## 2026-12-26: platform-engineer, T0-07 (PR 125, head 53571de). Not ready, two findings left
**Closed:** all three findings on `c440b74`. My earlier attacks now fail the check, by name. The PR's tests give 195 passed in my stand-in runner, and four more lines I broke were all caught. As before, that isn't the independent run.

1. **Medium: `config.json`, `other_roles` and `google_agents` can hold only one member per role** (`allowed_roles` reads `{role: member}`). Google can give `roles/editor` to two accounts at once, the API service agent and the default Compute account, as the PR's own fake cloud does. If the kill switch's project has two members on one role, only one can be listed: JSON keeps the last duplicate key and drops the first in silence. Fix: a list of members per role, refuse duplicate keys when loading, and a test for each.
2. **Low, wording: "none of them runs a workload"** (`test_default_services_hold_no_compute`). BigQuery is on the list and runs billed queries, so the claim goes too far. Say what the test shows: none of the five named compute services is on the list.
3. **Not verified: the 23 default services.** I couldn't open Google's page from the agent account. The independent runner should compare the list with the page and log the result.

**Next, platform-engineer:** fix 1 and 2, then wait for PR 127 on `main` and for the owner's reading of the kill switch project's roles.
**Next, data-engineer:** still hold the independent run of PR 125 until that final head. Item 3 is part of it.

## 2026-12-26: plan v8.8, A-091 and A-092 (PR 127, head bc773b4). Not ready, one finding
**Closed:** the A-091 wording. **Checked for A-092:** 371,882 bytes and SHA-256 `b796571a…edb9`, as stated; no manifest part missing; 92 amendments in §15; the whole Appendix A script runs to the end. With separate integer arithmetic, 70,070 cases of my own (every level 0.000 to 1.000, five spellings, n up to 10¹²) gave no wrong rank, and 3,000 random lists matched the definition. The new `1 - 0.95`, `0.07` and `10**400` asserts fail on the old code.

1. **Medium, §0 and Appendix A: "Ints of any size are accepted as values, and compared exactly" isn't true with NumPy floats.** `v.sort()` lets NumPy convert the int to a float:
   - `nearest_rank([np.float64(1), 10**400], 1)` raises `OverflowError`;
   - the maximum of `np.float64(2**53)` and `2**53 + 1` depends on the order they are given in, and one order returns the smaller value.

   Fix I tried, one line: `v.sort(key=lambda x: Fraction(int(x)) if isinstance(x, numbers.Integral) else Fraction(*x.as_integer_ratio()))`. With it, all these cases are right in both orders and the rank checks above still pass. It is slower on long lists; I didn't measure by how much. The other choice is to limit the claim to Python numbers and refuse such mixes. Add asserts for whichever is chosen. Either one changes the plan's hash.

## 2026-12-26: kill switch (PR 128, head 45c4327). Not ready
**Closed:** renamed budgets when the IDs are right, the $250 and $0.01 limits, small negative costs, huge or unreadable messages, currency, and the untested `stop_billing`. All tests in the file pass here, and six lines I broke were each caught.

1. **High, `stop_billing`: a failed unlink cuts off its own retry.** If project `a` fails, the loop still unlinks `HOST_PROJECT` and then raises so that Pub/Sub retries. By then the function's own project has no billing, so the retry can't be relied on, and `a` stays linked and can keep spending. `test_failed_unlink_tries_the_rest_then_raises` asserts this order. Fix: unlink the host only when every other project has succeeded, and change that test to match. That corrects a wrong expectation; it doesn't loosen the test.
2. **Medium: `HOST_PROJECT` is optional and never checked.** Unset or misspelled, the host is unlinked first (I ran both). Fix: require it at start-up, and when stopping, log an error if it isn't among the linked projects.
3. **Medium: wrong budget IDs plus a renamed budget still stop nothing.** That is logged as an unknown budget. The code can't know the right IDs, so `check.py` in PR 125 has to compare them with the live budgets.
4. **Low: the PR description is out of date.** It still gives limits of $300 and $1, and says negative costs stop billing. It should also say that the two budget IDs must be set before deploying, because the function now refuses to start without them. "Retry policy is on" needs its source.

## 2026-12-26: platform-engineer, T0-07 (PR 125, head 08d07a2). Not ready, one finding
**Closed:** several members per role, repeated keys, and the wording. The PR's tests give 217 passed in my stand-in runner, which isn't the independent run.

1. **Medium, `common.py`, `kill_switch_problems`: it doesn't check the settings PR 128 depends on.** With PR 128 the function needs `GROSS_BUDGET_ID`, `NET_BUDGET_ID` and `HOST_PROJECT`, and Pub/Sub retry. On the fake cloud, wrong or missing IDs, another project as host, and retry turned off all pass. Fix: compare both IDs with the live budgets' own IDs, require `HOST_PROJECT` to be the kill switch's project, and require the retry policy to be on.

Still open from before: the 23 default services (independent runner), A-091 (PR 127), and the owner's reading of the kill switch project's roles.

**Next, platform-engineer (T0-07):** fix finding 1 against PR 128's variable names, then wait for PR 127 on `main`.
**Next, data-engineer (T0-05, T0-17):** don't change `proofs/nearest_rank.py` yet. PR 127 now also holds A-092, the exact rank. Once it is on
`main`, copy the function from Appendix A exactly and record both amendments. The earlier size and hash (368,675 bytes, `f6396f88…`) are out of
date: use those of the plan on `main` after the merge. Your findings on T0-05 and T0-03 above are still open: work on those now.
**For the owner:** PR 127 describes A-092 as your decision. Your merge approval confirms it. PRs 127 and 128 each need one more fix first.

## 2026-12-26: T0-04L listings (PR 126, head 97f094a). Two low wording findings left
**Closed:** all four earlier findings. **Checked:** 404, 351 and 334 rows, and the sizes, match the README; no duplicate or malformed row; the only rows removed since `4dce7f8` are the 60, 59, 57 and 46 named, and none was added, so the earlier comparison with the withheld partner rows still holds. The hashes themselves can't be recomputed from the agent account.

1. **Low, README: the PC's `tryton/data/raw/` is called "a copy of the reference dataset with Windows line endings" as a fact.** That was my inference from names and sizes: 45 of its 46 files are larger than their same-named reference files, and one is identical. Nobody has shown the contents match. Fix: on the PC, convert the line endings of the text files in memory, compare the hashes with the reference and state the result; or write "appears to be, from names and sizes; contents not compared".
2. **Low, PR description:** its name-scan line still lists matches (pygments, `mercurial` and others) that are no longer in the listings. The README's version is right.

**For the owner:** after these two wording fixes I have no other finding on PR 126. The merge is yours to approve.

## 2026-12-26: the owner's six points
- **Registry PRs** now come from a frozen branch that is never pushed to again. PR 121 is replaced by one from `agent/orchestrator-registry-1`.
  Review notes stay on `agent/orchestrator`.
- **Test gate until T0-08:** the repository stays private. When GitHub's check can't run for lack of minutes, the PC's full suite on the PR's exact
  head, run by the owner's session, stands in. Each PR must say which of the two decided it. None has been decided yet.
- **PR 125 (21b3ca3), T0-07:** the finding is closed. Wrong or missing budget IDs, another host project and retry turned off now fail; 244 tests pass
  in my stand-in runner. No open code finding. Still waiting for: PR 127 on `main`, the kill switch project's roles from the owner, the independent run
  (with the 23 default services), and PR 128's final settings.
- **PR 126 (97f094a):** already reviewed; two low wording findings are left (entry above).
- **PR 128 (45c4327), now deployed as `billing-stop-00002`:** already reviewed at this head; it isn't ready (entry above). The self-test doesn't exercise a
  failed unlink, so it doesn't cover finding 1: after one failure the function unlinks its own project, and its retry can't be relied on.
- **PR 127 (bc773b4):** already reviewed; one medium finding is left (entry above). Fixing it changes the hash.

**Next, data-engineer:**
1. Now: the open findings on T0-05 (PR 123) and T0-03 (PR 124).
2. **T0-17**, once PR 127 is on `main`: merge `main` into your T0-05 branch, record A-091 and A-092, and make `proofs/nearest_rank.py` match the new Appendix A
   exactly. The ledger entry is v8.8 (A-001 to A-092), 371,882 bytes, SHA-256 `b796571a452ab82c8dc4b8a541553cfac76735fed1dc241a87ffb400a5faedb9`. Recompute both from
   the file on `main` first; if they differ, PR 127 changed again: use the recomputed values and say so in your log.
3. **T0-18 (new, not ready yet):** remove partner and vehicle names, and partner-derived numbers, from tracked files. Don't start until it is marked `ready`.
   Never write a real name in a log, commit message, branch name or test. Where a test uses a partner-derived value, replace it with a synthetic case that
   still fails when the code is broken; don't delete or loosen it.

**Next, platform-engineer:** nothing to change on T0-07 until PR 127 merges. If PR 128 renames a setting, follow it.

**For the owner, on T0-18:**
- The 668 lines are one vehicle's name, in 49 files. The partner's own name is in other files too; the task lists the 77 files that hold either. Are there other names?
- Which partner is it, `partner_a` or `partner_b`? The names go to the PC in a private list, never in Git.
- Which numbers count as partner-derived, and where do they go? Some result tables and documented claims rest on them.
- The edit doesn't remove names from Git's history. That is acceptable while the repository is private, but not if it is ever made public.
- PR 118 changes some of the same files: merge it or close it before T0-18 starts.
- The plan's own mention needs amendment A-093; the draft is with you in the session.

## 2026-12-26: data-engineer, T0-05 (PR 123, head a974db0). Strong update, not ready
**Closed:** the figures (95 of the expected file's 97 lines are identical to my own full run of Appendix A; the other two differ only in the rounding-noise figures (about 1e-16) that the PR says it doesn't compare), the byte count, the narrower claim, and rule 7. The PR's tests give 136 passed in my stand-in runner, the author's count. That isn't the independent run.

1. **Waiting: `nearest_rank`.** A-092 is in PR 127, which has one open finding. Don't change the function before PR 127 is on `main`; then do T0-17.
2. **Medium, `proofs/stats_lint.py`: "reported too often, never too seldom" isn't true.** A later import that reuses the name hides a banned call: `import numpy as np; np.percentile(x, 5)`, then `import math as np` inside a function, reports nothing. Fix: keep every meaning a name has in the file, and report if any is banned.
3. **Low, same file: more ways it can't see, none of them in the "Not seen" list.** `n: object = numpy`, `(n := numpy)`, `n, k = numpy, 1` and `def f(x, n=numpy)`, each followed by `n.percentile(...)`; `operator.methodcaller('median')`; `vars(np)['percentile']`; `df.describe()`, which returns quartiles. Detect them or list them, in the docstring and in the ledger, with a test for each.
4. **PRs 123 and 124 still conflict in `AGENT_LOGS/data_calibration.md`.** Merge 123 first, then `main` into 124.

## 2026-12-26: data-engineer, T0-03 (PR 124, head c68582a). Strong update, not ready
**Closed:** all nine findings of the second review, except the merge of `main`, which waits for PR 123. The PR's tests give 201 passed in my stand-in runner, the author's count. That isn't the independent run.

New: each record below is accepted.
1. **High, sessions: a `conformal_calibration` session already used for `fit`, or for `model_selection`.** Its scores are then no longer fresh, so the coverage guarantee built on them doesn't hold. The leakage rules cover only sealed sessions and one shared raw file. Fix: refuse any use that the role's frozen procedure doesn't allow; `FROZEN_USES` already lists them.
2. **High, `repeat_of`: a source that repeats one already used to fit can be sealed and `confirmatory_eligible: true`.** A re-encoded copy has another hash, so the raw-file rule can't see it. Fix: a repeat takes on the uses of the source it repeats, in both directions and through chains.
3. **Medium, the sealing rule (§2e) isn't checked.** A source with one session can have it sealed and be confirmatory. The plan needs at least 3 independent sessions, on separate days or dives, with a third sealed, rounded up; with fewer, everything is for development. If independence can't be read from the record, add a field for it.
4. **Medium, `confirmatory_eligible: true` is accepted for a `REFUSED`, `WITHDRAWN` or `PARKED` source.** Fix: require `ACTIVE` and not `REFUSED`.
5. **Medium, `possible_same_as`: a vehicle that may be the same as a development vehicle can say `used_in_development: false`,** and the link can be recorded on one side only. §2e keeps development vehicles out of V even with new sessions. Fix: refuse it until the identity is settled, and require the link on both sides.
6. **Low: two files crash the check** instead of being reported: an integer of 5,000 digits (`ValueError`) and `!!timestamp abc` (`AttributeError`).

**Next, data-engineer:** T0-03 findings 1 to 6, then T0-05 findings 2 and 3. T0-17 when PR 127 is on `main`.
**Next, platform-engineer:** hold the independent runs of PRs 123 and 124 until both have no open finding.

## 2026-12-26: data-engineer, T0-05 (PR 123, head fea8cf5). No open code finding; waits for PR 127
**No open code finding.** The lint findings are closed: all the hidden calls I listed are now reported, except `df.describe()`, which is listed as not seen, with a test. My new cases (`partial`, class attributes, loops, a conditional import, repeated `x = x.ma`) are all reported. 178 tests pass in my stand-in runner, the author's count. That isn't the independent run.

Before it can merge: PR 127 on `main`, then T0-17 (both amendments, and `nearest_rank.py` matched to Appendix A), my review of that change, and the independent run on that head. Test gate: not decided yet.

## 2026-12-26: data-engineer, T0-03 (PR 124, head 21540de). One low finding
**Closed:** all six findings. I tested the repeat and possible-duplicate rules on their own, directly and, for repeats, through a chain. 287 tests pass in my stand-in runner, the author's count. That isn't the independent run.

1. **Low, `sealing_errors`: three "independent" units can have the same start time.** Three sessions of one vehicle, all starting at `2026-01-01T10:00Z`, with units `d0`, `d1` and `d2`, are accepted and can be confirmatory. One vehicle can't make three dives at once, so this is one dive split up or a wrong record. Fix: when start times are known, refuse the same vehicle and start time in two units, comparing times after converting offsets to UTC. Say in the log that `unknown` times can't be checked.

I agree with reading "a third" as at least a third, rounded up. Your other stated limits are fair: they need a person to check the record.

Before it can merge: this fix, PR 123 merged first, `main` merged in, and the independent run on that head. Test gate: not decided yet.

**Next, data-engineer:** the T0-03 finding above. Then wait for PR 127 on `main` and do T0-17. T0-18 isn't ready.
**Next, platform-engineer:** no independent run yet. PRs 123 and 124 both still change.
**For the owner:** PR 127 now holds up PRs 123, 124 and 125. It needs one fix (large integers compared with NumPy floats) and your approval to merge.

## 2026-12-26: data-engineer, T0-03 (PR 124, head 2c874a6). No open code finding; waits for PR 123
**No open code finding.** The start-time finding is closed: the same instant written with another offset, with seconds or with decimals is refused, and real separate dives still pass. The records still accepted (dates with no time, `unknown`, one time without an offset) are limits the log states. 306 tests pass in my stand-in runner, the author's count. That isn't the independent run.

Before it can merge: PR 123 merged first, `main` merged in (the two conflict in `AGENT_LOGS/data_calibration.md`), and the independent run on that head. Test gate: not decided yet.

**Next, data-engineer:** nothing to change on T0-03 or T0-05 until PR 127 is on `main`. Then T0-17.

## 2026-12-26: plan v8.8 (PR 127, head ba78147). One low finding
**Closed:** ints mixed with `np.float64`, in both orders. **Checked:** 373,046 bytes and SHA-256 `690dc46e…c87c`, as stated; no manifest part missing; 92 amendments; the whole Appendix A script runs to the end, and its output matches PR 123's expected file except for the two rounding-noise lines. My 70,070 rank cases and 3,000 random lists are still all right.

1. **Low, Appendix A, `_exact_value`: "NumPy floats compare exactly" isn't true for `np.longdouble` on Linux.** `Fraction(float(x))` first rounds to 64 bits. On x86 Linux, where the official runs happen, `np.longdouble` has more bits, so two different values can tie and their input order decides the answer; a finite value above about 1.8e308 becomes infinite, and `Fraction` raises `OverflowError`. On this Mac `longdouble` is 64-bit, so I showed the wrong order with a stand-in type, not on Linux. Fix, one line: `return Fraction(*x.as_integer_ratio())`. Every Python and NumPy float type has that method, and with it the stand-in and all my other cases are right.

## 2026-12-26: kill switch (PR 128, head c811f01). One medium and one low finding
**Closed, when `HOST_PROJECT` is right, as the PR says it is live:** the retry. After a failed unlink the function keeps its own project linked. All 14 tests pass here, and four lines I broke were each caught.

1. **Medium, still open from `45c4327`: `HOST_PROJECT` is optional and unchecked.** Unset, blank or misspelled, the function's own project is treated like any other. With one failed unlink it was cut off anyway (I ran all three), and then the retry can't be relied on. Fix: use `_required("HOST_PROJECT")`, and if that name isn't among the linked projects, log an error. PR 125's check covers the live value, but only when someone runs it.
2. **Low, PR description:** it still says that after a failed unlink the function "tries the rest, then raises". Add that it keeps its own project linked. It should also say that the live revision is older than this head until it is redeployed.

Suggestion: fix 1 first, so one redeployment covers both.

## 2026-12-26: T0-04L listings (PR 126, head 0113512). No open finding
**No open finding.** Both wording findings are closed. The new statement (1 file identical, 45 identical after converting line endings) agrees with my own comparison of sizes and hashes in the earlier listing (1 identical, 45 larger). The comparison itself was run on the PC by the owner's session; I can't repeat it here.

Before it can merge: the test gate (not decided yet) and the owner's approval. This PR changes no code.

**Next, data-engineer:** T0-17's size and hash have changed again (now 373,046 bytes, `690dc46e…`) and may change once more. As before, take both from the plan on
`main` after PR 127 merges. Copy the function from Appendix A only then.
**For the owner:** PR 126 is ready for your decision once its test gate is decided. A-093 (the name in the plan) would also change the plan's hash, so it is best added
to PR 127 together with the one-line fix.

## 2026-12-26: PR 129 merged by the owner (bea147c); the registry is on main
PR 129 doesn't say which test run decided it.

## 2026-12-26: plan v8.8 (PR 127, head d81d76c). No open finding
**No open finding.** Every float type now keeps its exact value. **Checked:** 374,163 bytes and SHA-256 `705f5e29…7d3b`, as stated; no manifest part missing; 92 amendments; my 70,070 rank cases and 3,000 random lists; and 4,000 new random lists mixing ints, `Fraction`s, Python and NumPy floats and a stand-in for a wide `longdouble`: none wrong. The whole Appendix A script runs to the end, and its output matches PR 123's expected file except for the two rounding-noise lines. All of this ran on the Mac, so it is exploratory. A real wide `longdouble` hasn't been tested: that needs the Linux run.

**Before it can merge:** the test gate (not decided yet) and the owner's approval. If the owner wants A-093 (the vehicle name in the F-03 row) in the same edition, add it before merging; the size and hash then change once more.

## 2026-12-26: kill switch (PR 128, head 1235889). No open code finding
**No open code finding.** A missing or blank `HOST_PROJECT` now stops the function from starting. One that isn't linked is logged, and everything is still stopped. All 15 tests pass here, and three lines I broke were each caught.

**Known limit:** if `HOST_PROJECT` names the wrong project and another unlink fails, the function's own project is still cut off; the code can only log it. PR 125's check compares the live value with the right one, so run that check after every deployment.

**Before it can merge:** the test gate (not decided yet; GitHub's check doesn't run this file, so run it as well) and the owner's approval. **The live revision is still `45c4327`, which has the retry problem.** Redeploying needs the owner's OK.

**Next, data-engineer and platform-engineer:** nothing until PR 127 is on `main`. Then the data-engineer does T0-17 (size and hash from the plan on `main`), and the
platform-engineer merges `main` into the T0-07 branch.
**For the owner:** PRs 126, 127 and 128 have no open finding. Each needs its test gate decided and your approval.

## 2026-12-26: PR 126 merged by the owner (9a1c974); T0-04L stays in review
- The open listings are on `main`, and the T0-03 validator (PR 124) runs cleanly with them in place.
- PR 126 doesn't say which test run decided it. Neither does PR 129.
- **T0-04L isn't done yet.** Its finish line includes "no partner names, counts or hashes in Git", and GitHub still serves the closed PR 122
  (`refs/pull/122/head`), which has partner hashes. Only GitHub Support can remove it, at the owner's request.

**For the owner:** ask GitHub Support to remove the cached commits of PR 122, or tell me that T0-04L may be marked done with this recorded as an exception while the
repository is private. Next merge: PR 127.

## 2026-12-26: PR 127 merged by the owner (991057f). Plan v8.8 is on main; T0-17 is ready
Checked on `main`: 374,163 bytes, SHA-256 `705f5e29adc6a73f17d6d5e57b879d5d10ad9cd79674cdba6c8d6dce31277d3b`. PR 127 doesn't say which test run decided it.

**Next, data-engineer (T0-17, in PR 123):**
1. Merge `main` into `agent/data-t0-05`. Don't rebase or force-push.
2. Record A-091 and A-092 in `proofs/PLAN_AMENDMENTS.md`, matching §15.
3. Copy the functions from the new Appendix A into `proofs/nearest_rank.py` exactly, and the whole script into `proofs/plan_calcs/coverage_power.py`.
4. Set the ledger's plan entry to v8.8 (A-001 to A-092) with the size and hash above.
5. The tests that record the old limits (`1 - 0.95`, `10**400`) must now demand the right answer. Widen the P-0.2 claim only as far as the tests show: levels with
   at most three decimals, the refusal of other float levels, and exact ordering of mixed types. Compare the rank with integer arithmetic, not with the function itself.
6. Show that each new or changed test can fail. A real wide `np.longdouble` can't be tested on Windows: say so in the limits, for the Linux run.
7. Then push and stop. PR 124 (T0-03) waits until PR 123 is merged.

**Next, platform-engineer (T0-07, PR 125):** merge `main` into `agent/platform-t0-07`, check `config.json` and the README against §2c and §2d of plan v8.8, run your
tests and push. The kill switch project's roles still come from the owner.

**For the owner:** PR 128 has no open finding; it needs its test gate, your approval, and then a redeployment.

## 2026-12-26: platform-engineer, T0-07 (PR 125, head 59be1d2). No open code finding
**No open code finding.** The scripts, config and tests are unchanged since `21b3ca3`; only the README and the log changed, and plan v8.8 is merged in. I compared the bucket placement, the retention, the regions and the quota with §2c and §2d: no difference. 244 tests pass in my stand-in runner (not the independent run).

Before it can merge:
- the kill switch project's roles, from the owner, added to `other_roles`;
- PR 128 merged and deployed, because `apply.py` refuses to start without its settings;
- the independent run on the final head, with the 23 default services checked against Google's page;
- the test gate. **The PC can't stand in for GitHub's check from this account yet:** the log reports 7 failures and 49 skipped tests in the full suite.

## 2026-12-26: the PC's full suite doesn't pass in the platform-engineer's account
From the platform-engineer's log, at 53571de: 1,797 passed, 7 failed, 49 skipped, of 1,853. I haven't run it.
- The 7 failures are `WinError 1314`: that Windows account may not create symbolic links. `calibration/` was the same as on `main`, so PR 125 didn't cause them.
- 38 of the skips need the BlueROV2 and DFKI datasets, which that checkout doesn't have. GitHub's check downloads both.
- **A run with failures or with those tests skipped doesn't decide a merge.** Don't mark the tests as skipped or expected to fail.

**Next, platform-engineer:** nothing on T0-07 until the owner sends the roles. Then add them, each checked against Google's service agents page, and push.
**For the owner:** a PC run counts only if the account that runs it may create symbolic links (Windows Developer Mode allows it) and has both datasets. Did your runs for
PRs 126, 127 and 129 have both, or did GitHub's check decide them?

## 2026-12-26: data-engineer, T0-05 and T0-17 (PR 123, head 96256f9). No open finding
**No open finding.** This covers T0-05 and T0-17. Checked on this head:
- `nearest_rank.py` has the functions of the plan's Appendix A, and `coverage_power.py` is the whole script;
- the ledger has the merged plan's size and hash, and all 92 amendments match §15;
- my own integer check of every three-decimal level, written three ways, with up to 10¹² values, and 5,000 random lists against the definition: none wrong;
- the lint is ok, with nothing outside the baseline;
- 231 tests pass in my stand-in runner, the author's count. That isn't the independent run.

The changed tests now demand the right answer where they used to record the old limits, as asked. The P-0.2 claim states its limits, including that a real wide `np.longdouble` is untested until the Linux run. Every ledger entry stays `PENDING` until `strathe-t1` exists.

**Before it can merge:** the independent run on `96256f9`, the test gate (not decided yet), and the owner's approval. GitHub's check doesn't run `proofs/`, so it can't replace the independent run.

T0-17 is now in `review`.

**Next, platform-engineer: the independent run of PR 123, at exactly 96256f9.** In a clean, detached worktree of that commit, not the author's: `python -m pytest proofs -q`,
`python proofs/plan_manifest.py` and `python proofs/stats_lint.py`. Record in your log, on your own branch: the commit (`git rev-parse HEAD`), Python and NumPy
versions, the full counts of passed, failed and skipped, and any failure's output. Change nothing. Then push.
**Next, data-engineer:** nothing on PR 123: a new push would void the run. When PR 123 is on `main`, merge `main` into `agent/data-t0-03` (one conflict, in
`AGENT_LOGS/data_calibration.md`: keep both sides), run its tests and push.
**For the owner:** the full calibration suite for PR 123 must come from GitHub's check, or from a PC account that can make symbolic links and has both datasets.

## 2026-12-26: PR 123, independent run at 96256f9
**Independent run at `96256f9`: passed, as recorded by the platform-engineer** (`AGENT_LOGS/platform.md` at `ecf506c`; I didn't run it). In a clean worktree of that commit: `python -m pytest proofs` 231 passed, 0 failed, 0 skipped; `plan_manifest.py` and `stats_lint.py` ok. Windows, Python 3.13.5, NumPy 2.5.2, so a real wide `np.longdouble` is still untested. The run is exploratory: the ledger entries stay `PENDING`.

**Left before it can merge:** the full calibration suite on this head (test gate not decided yet), and the owner's approval. This PR changes nothing under `calibration/`, `.github/` or `requirements.txt`.

**Next, platform-engineer:** thank you, nothing more on PR 123. T0-07 waits for the owner's list of roles. PR 125's head is now ecf506c; only its log changed since my review at 59be1d2.
**For the owner:** PR 123 needs only the calibration suite's result and your approval.

## 2026-12-26: PRs 128 and 130 merged by the owner; GitHub's test check is the gate again
- PR 130 (e73a988) and PR 128 (bff51ab) are on `main`. `infra/billing_stop/` there is identical to the head I reviewed, `1235889`.
- **Reported by the owner, not checked by me:** the kill switch runs that code as `billing-stop-00003`, and its self-test passed.
- **Test gate:** GitHub's check on the PR's exact head decides again, until `strathe-t1` (T0-08). The PC's full suite no longer stands in.
  The check still doesn't run `proofs`, `tests/registry`, `infra/projects` or `infra/billing_stop`, so those still need the independent run.
- **PR 123 (96256f9):** the check is running. If it passes, only the owner's approval is left.
- **PR 125 (ecf506c):** the check is running. Still needed: the owner's list of kill switch project roles, then a new head with its own check and
  independent run.
- **PR 124 (2c874a6):** waits for PR 123, then merges `main`, which gives a new head to check.

**Next, data-engineer and platform-engineer:** nothing yet. Don't push to PR 123 or PR 125: a push cancels the running check.

## 2026-12-26: owner's decision, the repository stays public
- **Decision:** the repository stays public, for GitHub's test minutes. The owner reports that the partners agree to their data being public.
  I haven't seen the agreements.
- **What this doesn't change yet:** the plan is frozen, so A-079, A-082 and decision #26 stand as written until the owner amends them. No agent
  adds partner data or details to Git, and T0-18 stays `pending`.

**For the owner:**
1. Are the partners' agreements in writing? They belong in the private record, never in Git. The registry can then hold each one's date and SHA-256.
2. The reference dataset has its own authors, the Ocean Systems Lab. Decision #26 asks for CC BY 4.0 or their written permission before a public
   repository. Does the agreement include them?
3. Should T0-18 still remove the names, or be dropped? Keeping them needs an amendment to the plan.

## 2026-12-26: plan v8.9, A-093 (PR 131, head f6f2304). One finding, on the merge order; none on the text
The owner says the partners' and dataset authors' agreements are in writing, which closes questions 1 and 2 of the last entry. T0-18 goes ahead (question 3).

**Checked:** 375,450 bytes and SHA-256 `3dee3aaa75bfeafc70da3004ba9919d2bd3135db2feb1e6938edaa2fab0a2843`, as stated; 93 amendments, none missing or repeated;
Appendix A unchanged; only `REMEDIATION_PLAN.md` and `CLAUDE.md` change, and every change belongs to A-093. The vehicle's name is gone from the plan. It was in
49 tracked files, as the amendment says; the other 48 are all in T0-18's list. I don't have the owner's list, so I checked that one name only.

1. **Medium, merge order: P-0.1 fails on `main` between PR 131 and the data agent's record.** I merged 123, then 131, in a scratch copy: `plan_manifest.py` reports the
   old hash, the old size and A-093 missing. GitHub's check doesn't run `proofs`, so it stays green. Nothing in PR 131 needs to change. New task **T0-19** covers the record:
   it should be the next PR merged after 131, with nothing in between.

**Before it can merge:** PR 123 on `main`, GitHub's check on this head (running), and the owner's approval of the merge.

**Limit of P-1.9:** the private list can't be in CI, so the owner has to run the scan. In T0-18 it must ignore case and treat spaces, hyphens and underscores alike.

## 2026-12-26: T0-07 (PR 125), the kill switch project's roles from the owner
The owner read these from the live policy on 26 Dec 2026. `other_roles` takes `{number}`. With the full list, `check.py`'s role check passes against a stand-in policy
made from the same list; that shows the format works, not what is live.

**Next, platform-engineer:** once the check on `ecf506c` has finished, not before, add these to `other_roles`. Check each Google-made account against Google's service agents page;
if one isn't there, say so in your log and stop.
- `roles/eventarc.eventReceiver` and `roles/run.invoker`: `serviceAccount:sa-billing-stop@strathe-remediation-plan.iam.gserviceaccount.com`
- `roles/cloudbuild.builds.builder`: `serviceAccount:{number}@cloudbuild.gserviceaccount.com` and `serviceAccount:sa-fn-build@strathe-remediation-plan.iam.gserviceaccount.com`
- `roles/artifactregistry.serviceAgent`: `serviceAccount:service-{number}@gcp-sa-artifactregistry.iam.gserviceaccount.com`
- `roles/cloudbuild.serviceAgent`: `serviceAccount:service-{number}@gcp-sa-cloudbuild.iam.gserviceaccount.com`
- `roles/cloudfunctions.standardServiceAgent`: `serviceAccount:service-{number}@gcf-admin-robot.iam.gserviceaccount.com`
- `roles/containerregistry.ServiceAgent`: `serviceAccount:service-{number}@containerregistry.iam.gserviceaccount.com`
- `roles/eventarc.serviceAgent`: `serviceAccount:service-{number}@gcp-sa-eventarc.iam.gserviceaccount.com`
- `roles/pubsub.serviceAgent`: `serviceAccount:service-{number}@gcp-sa-pubsub.iam.gserviceaccount.com`
- `roles/run.serviceAgent`: `serviceAccount:service-{number}@serverless-robot-prod.iam.gserviceaccount.com`

**Hold `roles/editor` until the owner answers below.** Prepare the change, but push only once, with that answer in it.

**For the owner: Editor on two unused accounts (medium).** The default Compute Engine and App Engine accounts can change the kill switch's project, so anything running as either
could switch it off. If they are listed and you remove the role later, the check would accept it coming back in silence. I suggest leaving `roles/editor` out: the check
then fails, naming both accounts, until you remove it. By your account nothing uses them; the function and its build have their own accounts.

**Next, data-engineer:** don't push to PR 123. After PR 123 merges, merge `main` into `agent/data-t0-03` (T0-03). T0-19 starts when 123 and 131 are both on `main`. T0-18 stays
`pending` until T0-19 is done and the owner has answered: which numbers count as partner-derived, and whether PR 118 is merged or closed first. The private list of names must also reach the PC, outside Git.

**Registry:** T0-19 added; T0-18 now depends on it.

## 2026-12-26: owner's answers on T0-07, T0-18 and PR 118
1. **T0-07 (PR 125): leave `roles/editor` out of `other_roles`.** The check then fails and names the two unused default accounts. That is expected until the owner
   removes both grants, right after PR 125 merges. Don't loosen the check to make it pass.
2. **T0-18 keeps its full scope: names and partner-derived numbers.** The owner hasn't said that the numbers may stay, so the task and its finish line are unchanged.
3. **PR 118 is closed for now, unreviewed.** Its branch is kept at `418baf8`. It no longer holds up T0-18.

**Next, platform-engineer:** the hold is lifted. Once the check on `ecf506c` has finished, not before, add the roles listed in the last entry without `roles/editor`, say in the
README why the check fails until those two grants are gone, run your tests and push once.
**Next, data-engineer:** no change. T0-18 still waits for T0-19, the private list of names, and the owner's confirmation of which numbers count.

## 2026-12-26: owner's decisions, for every agent
- **A-093 is rewritten (PR 131).** Both partners agreed to be named, and to the partner-derived results already in the repository being public. **T0-18 is dropped.** This replaces
  what earlier entries say about it. Unchanged: raw partner data, session lists, file names, counts and hashes stay out of Git (A-082); registry records use `partner_a` and
  `partner_b`; a new partner-derived result needs that partner's agreement (A-085).
- **Pushing:** put all fixes for one review in a single commit, and never push while a check runs on your PR.
- **Independent runs** stay with the other PC agent. **No cloud job** runs without the owner's go, and every study is sized against the remaining credit first.
- **Phase 0 should finish in about 8 to 10 days.** This doesn't lower the standard: an open finding still stops a merge.
- **Merge order:** PR 123, then 131, then T0-19 (the A-093 record), with nothing between 131 and T0-19.

## 2026-12-26: plan v8.9, A-093 rewritten (PR 131, head 7da76b6). No open finding
**Checked:** 375,356 bytes, SHA-256 `a1230fe19c623df2c0ba25518f86ed862a7c83070589fe8cff08be754328709e`, as stated; 93 amendments, none missing or repeated; Appendix A, P-1.9 and
the F-03 row are the same as on `main`; every change belongs to A-093. The earlier review, at `f6f2304`, is void.

**Before it can merge:** PR 123 on `main`, GitHub's check on this head, and the owner's approval. T0-19 must follow at once: until then P-0.1 fails on `main`.

## 2026-12-26: platform-engineer, T0-07 (PR 125, head 1788456). No open code finding
The 11 role holders match the owner's list, and Editor is left out, as decided. Read, not run by me. The new tests check that a stranger in a listed role, another project's agents
and Editor on either default account all fail. The different role name for the Cloud Functions agent is what the owner read live; the log explains it.

**Next, data-engineer: the independent run of PR 125, at exactly `1788456`,** in a clean worktree: `python -m pytest infra/projects -q` and `python -m pytest infra/billing_stop -q`. Also check the
23 default services in `config.json` against Google's page. Record the commit, versions and full counts in your log.
**Before it can merge:** that run, GitHub's check on this head (running), and the owner's approval.

## 2026-12-26: owner's session, T0-01 scripts (PR 132, head 7dc1f55). Not ready
**Independent run at `7dc1f55`:** `python3 scripts/archive/test_archive_copy.py` gives 18 ok, 0 failed, none skipped (Mac, `strathe-agent`, Python 3.13.5, rclone 1.74.3). The PC can't stand in: the tests
use `ps`, `id` and a shell script. GitHub's check doesn't run them. I then ran the script on synthetic drives. Each result below comes from a run.
1. **High, README line 33: the example puts `MANIFEST.sha256` in the open group, so it is uploaded unencrypted.** It lists every partner file's name and hash. In my run it named a partner file in the
   open bucket. That breaks A-082, and it lets `sa-archive-open` read partner details. `_move_logs/`, also in the example, may do the same: check it. Fix: refuse to run if the manifest is in the open group;
   put it in a restricted group. If the open copy needs a manifest, write one with open files only.
2. **High, `classify` (`archive_copy.py:124`): a forgotten partner folder under a listed open folder is uploaded in clear, and the run says `VERIFIED`.** The docstring and the README say this can't happen. It is
   caught only if the folder is also listed as restricted. Fix: before the passphrases, show on the terminal every folder that would go to the open bucket, with file counts, and require a typed
   confirmation; correct both statements.
3. **Medium, `--immutable`: once the drive gains a file, the script can't run again.** The manifest changes, so its own object differs, and rclone exits 6. The README calls a re-run safe. Fix: store the manifest
   under a name with its hash or date.
4. **Medium, passphrases:** a re-run with another passphrase makes a second full copy and says `VERIFIED` (3 objects became 6); two partners may share one passphrase, although A-084 wants a key for each, so
   that one can be destroyed. Fix: refuse equal passphrases, and refuse a group whose existing objects this passphrase can't read.
5. **Medium, the sample restore can be empty.** `--sample 0`, or a group whose files are all above the size cap, restores nothing and still gives `VERIFIED`. T0-01's finish line needs a sample to restore. Fix: at
   least one file from every group that has files, or refuse.
6. **Medium, `restore` has no protection.** It runs while the agent account does, creates the folder readable by every account (mode 755) for decrypted partner files, and overwrites existing files: pointed at the
   drive, it replaced a file there. Fix: the same agent check as `run`, mode 700, and refuse a destination that isn't empty or is inside the drive or a Git tree.
7. **Medium, README line 83 says the run record "can be cited in the ledger".** It has file counts and bytes per partner, which A-082 keeps out of Git. Fix: cite only the record's SHA-256 and result.
8. **Low:** a file name that starts with `#` or ends in a space is skipped by `--files-from`, so the run is refused after the upload has been paid for. Use `--files-from-raw`.
9. **Low, cost:** the README calls `cryptcheck` "cents", but it reads every encrypted object. A web search of Google's price page gives Archive reads the same price as writes ($0.05 per 1,000, so $0.50 per 10,000). Check the
   page, and have `plan` count those reads too.
10. **Low:** the tests print `ok` when rclone is missing, although the main ones did nothing. Count them as skipped and exit non-zero.

**"Who uploads": an amendment is needed.** §2d says only `sa-archive-open` and `sa-archive-restricted` can write to `strathe-store`, and that they can't delete or overwrite. The owner's login can do both, and
`--immutable` limits the script, not the login. But Phase 0 puts this copy first, before those accounts are made, so the plan disagrees with itself, and it changes only by amendment. Suggested A-094: the
owner's login may make the first copy only, with this script, and is revoked afterwards; the finished copy is checked again through the two accounts once they exist. **It is the owner's decision.** It
should be a separate PR, after 131.

**Next, owner's session:** fix 1 to 10 in one commit, with a test for each code change.

## 2026-12-26: registry, and what each agent does next
**Changed:** T0-18 dropped. T0-01 depends on T0-07 and is in `review`. T0-06 is `ready`. T0-14 and T0-15 are split, because their proofs need the drive and the cloud, but their code doesn't: **T0-14A**
(statistician) and **T0-15A** (physics) are `ready` now and share no files. The export script is `scripts/archive_pull.py`, the plan's name for it.

**Agreed between T0-14A and T0-15A** (plan §2d): tombstones are `data_registry/deletions/<request_id>.yaml`. Both use `request_id` and `objects`, a list of `id` and `sha256`; physics owns the format. Statistician:
the monthly check and the export skip every hash listed there, and stop if a tombstone can't be read.

- **Next, platform-engineer: T0-06,** in a new branch `agent/platform-t0-06` from `main`. Don't push to PR 125. No image is pushed anywhere.
- **Next, data-engineer:** the independent run of PR 125 above. When 123 is on `main`, merge `main` into `agent/data-t0-03` and push. When 131 is on `main` too, T0-19 comes first.
- **Next, statistician: T0-14A,** branch `agent/validation-t0-14a` from `main`. Read §2d and P-0.14. Use temporary folders and fakes, never a real drive or cloud.
- **Next, physics-engineer: T0-15A,** branch `agent/physics-t0-15a` from `main`. Read §2d and P-0.15. The script must do nothing without an approved request file, and a dry run is the default. Synthetic partner only.
- Physics runs the statistician's tests independently, and the statistician runs physics's.

**For the owner, on the 8 to 10 days:** the longest chain is T0-07, T0-08, T0-11, T0-13, T0-14, T0-15, and the platform-engineer owns the first four. More agents don't shorten it. What does: merging and applying PR 125
quickly, and your cloud steps not waiting. T0-14 also needs T0-01 and T0-02 on the drive.

## 2026-12-26: PR 123, GitHub's check passed at 96256f9
**Test gate: decided by GitHub's check** on the exact head: 1,832 passed, 0 failed, 21 skipped; fleet suite 143 passed. The skipped tests need tools or data that GitHub's machine doesn't have (Gazebo,
Docker images, LCM, macOS, the SOLAQUA bags, converted DFKI files). PR 127's passing run has the same counts. Both pinned public datasets were there. With the independent run of `proofs` (231 passed) and
no open finding, **PR 123 is ready for the owner to merge.**

**Next, data-engineer, once 123 is on `main`:** merge `main` into `agent/data-t0-03` and push once. T0-19 comes first as soon as 131 is also on `main`.

## 2026-12-26: PR 123 merged by the owner (538e610). T0-05 and T0-17 are done
P-0.1 and P-0.2 passed in the independent run on the merged head. In the ledger they stay `PENDING` until `strathe-t1` exists.

## 2026-12-26: plan v8.10, A-094 and A-095 (PR 134, head f50290d, on top of PR 131). Not ready
**Checked:** 378,735 bytes, SHA-256 `56845a9fe31b52765c6f6d4bfe3d225b33bd2779d937db60304db1fe5e6ddc60`, as stated; 95 amendments, none missing or repeated; Appendix A unchanged; it contains PR 131's head.
A-094 says what I suggested. The decisions are the owner's; these findings are about whether the text carries them out.
1. **Medium: A-095 lifts one rule, but others still forbid the upload.** It makes an exception to "no record means no access" (§2d). It doesn't mention A-060 in §2c, "No partner upload before the access tests pass", or its
   echoes: the upload rule above it, §11 (A-060, A-067, A-072: before any partner data are uploaded), the "in use after" table, and the note after the Phase 0 steps. P-0.12 needs T0-13, long after T0-01.
   Fix: name these in A-095 and say why this copy is different: it is encrypted on the Mac, the keys never reach the cloud, and no agent or job has a role in `strathe-store`. The rules stay for every other upload.
2. **Medium: A-095 decides in advance what the rights record will say.** "Each says `archive_copies: allowed`" is written before anyone records what the agreements say. The owner reports that they are in writing. Fix:
   the record says `allowed` only if that partner's written agreement covers archive copies, and cites its date and SHA-256; if not, the refusal route in A-095 applies.
3. **Low: A-094's second check needs two details.** `sa-archive-restricted` can't decrypt, so the comparison with the manifest has to happen on the Mac, with the owner's keys. Reading back every object also costs
   credit: about as much as the uploads, plus retrieval and download per GB. Say both, and size it before it runs.
4. **Low, PR description:** it still gives the size, hash and title of A-094 alone.

**Merge order, a simpler way (the owner decides):** the data agent merges PR 134's final head into the T0-19 branch and records A-093, A-094 and A-095 there. That one PR then brings 131 and 134 with it, needs one check, and
P-0.1 never fails on `main`. **Next, data-engineer:** don't start T0-19 until the owner has chosen.

## 2026-12-26: owner's session, T0-01 scripts (PR 132, head 110d83c). Strong update, not ready
**Independent run at `110d83c`:** 28 ok, 0 failed, 0 skipped (Mac, `strathe-agent`, rclone 1.74.3). All ten findings are answered in the code; I repeated my break of finding 1, and no partner path is in the open bucket any
more. What is left, each from a run on a synthetic drive except number 5:
1. **High, `open_folders`: the list hides a forgotten partner folder below the third level, and never names loose files.** With `01_raw_logs/public/2025/PARTNERX/dive.bin`, the owner is shown only `01_raw_logs/public/2025/`,
   types the confirmation, and it is uploaded in clear. A loose `PARTNERY_dive.bin` in an open folder is only part of a count. Fix: show every folder that holds files, whatever its depth, or stop at any folder that has more below
   the cut; write the full list of open files to a private file for the owner to read before confirming.
2. **High, `restore` needs the drive. I missed this in my first review.** `_prepare` reads `MANIFEST.sha256` from the drive, so with the drive gone, which is what this copy is for, every restore is refused. Fix: restore the manifest from
   the cloud first, then the group, with no drive attached, and test it with the drive folder deleted. The classes file is needed too: keep an encrypted copy with the manifest.
3. **Medium, `_check_dest`: a restore can still land in a Git tree.** `repo/a` is refused, but `repo/a/b`, where `a` doesn't exist yet, is accepted, and partner files are written there. Fix: test the nearest folder that exists.
4. **Low, same function: another letter case gets past the drive check.** `/…/STRATHE_DATA/out` wrote onto the drive, because macOS ignores case. Fix: compare with `os.path.samefile` up the parents.
5. **Low, `classify`'s own docstring** still says a missed partner folder can't fall into an open prefix. The module docstring and the README are right.

**Next, owner's session:** fix 1 to 5 in one commit, with a test for each code change, after the running check ends. T0-01 can't run before PRs 125 and 134 are merged.

## 2026-12-26: owner's answers on the first archive copy and on T0-19
1. **Partner data may be kept encrypted in the cloud.** The owner confirms it, answering whether both written agreements cover an encrypted copy in Google Cloud. I haven't seen the agreements. So both partners stay in the
   first copy, and finding 2 on PR 134 needs only its wording: each record cites the agreement's date and SHA-256.
2. **The data agent lands the plan as one PR (T0-19).** PRs 131 and 134 aren't merged on their own. This replaces the earlier merge order.

**Next, owner's session:** fix the findings on PR 134 in one commit, title and description included. Don't change PR 131.
**Next, data-engineer: T0-19, only after this log says that PR 134's corrected head has no open finding.** It will name the exact commit. Then:
1. Branch `agent/data-t0-19` from `main`; merge that exact commit. Never edit `REMEDIATION_PLAN.md` or `CLAUDE.md` by hand.
2. Record A-093, A-094 and A-095 in `proofs/PLAN_AMENDMENTS.md`, and the plan entry in `proofs/LEDGER.md`. Recompute the size and SHA-256 from the file.
3. Run `python -m pytest proofs -q`, `python proofs/plan_manifest.py` and `python proofs/stats_lint.py`. Push once and open the PR. The platform-engineer makes the independent run.

Until then: the independent run of PR 125 at `1788456`, and `main` merged into `agent/data-t0-03`.

**Registry:** T0-19 rewritten for this; T0-04's finish line now covers the agreements and the T0-01 copy.

## 2026-12-26: PRs 125 and 124, T0-19, and wording for PR comments
**PR 125 (T0-07, head 1788456): no open finding.** The data-engineer's independent run passed at `1788456`: 274 tests (259 + 15), 0 failed, 0 skipped, and the 23 default services match Google's page
(`AGENT_LOGS/data_calibration.md` on `agent/data-run-125`, `7c68971`; I read it, I didn't run it). Left: GitHub's check on this head and the owner's approval. Then the owner runs `apply.py`.

**PR 124 (T0-03, head c2d3388): no open finding.** `main` is merged in. The schema, the validator and its tests are identical to `2c874a6`, which I reviewed; the listings come from `main`. Left: GitHub's check on this head, an
independent run and the owner's approval. **Next, platform-engineer:** that run, at exactly `c2d3388`: `python -m pytest tests/registry -q`, `python -m pytest proofs -q` and `python scripts/registry_check.py`.

**T0-19 also gets `proofs/test_p0_1.py`,** as the data-engineer proposed. The test expects exactly 92 amendments. Change the count to 95 and the range in the test's name to A-001 to A-095. Keep them exact: no "at least".
Thank you for finding this before it broke.

**How PRs 131 and 134 are combined:** the T0-19 branch merges PR 134's corrected head, which already contains 131's. Nothing is copied by hand. Merging the T0-19 PR lands both.

**Comments on PRs, from now on:** a review starts "Orchestrator review of `<sha7>`" and says "No open finding" or "not ready"; the agent who made an independent run comments "Independent run at `<sha7>`: passed", with the counts,
on the PR itself. Never write either for a commit you didn't review or run.

**For the owner, on the merge watcher:**
1. Every comment is posted by the same GitHub login, so the watcher can't tell my review or an independent run from a comment by the PR's author. It should only flag PRs; a person still merges (CLAUDE.md, rule 2).
2. `proofs/`, `AGENT_TASKS.yaml` and the validators and tests that decide a merge aren't in the always-ask list. A changed ledger entry or a loosened tolerance could look routine. Please add at least `proofs/`, `tests/`, `calibration/tests/`
   and `scripts/registry_check.py`.

## 2026-12-26: PR 125 passed its check, but it was closed without being merged
**GitHub's check passed at `1788456`:** 1,832 passed, 0 failed, 21 skipped; fleet suite 143 passed. The independent run passed too, and there is no open finding. But the PR was closed at 17:26 UTC, not merged, with no reason given, so
T0-07 isn't on `main`. The branch is intact and still merges cleanly. I haven't reopened it. **For the owner:** was that meant? T0-08, T0-10 and T0-11 wait for T0-07, and so does the archive copy.

PR 133 (registry) is merged (4e4d11b), decided by GitHub's check on `785db15`. PR 131's check passed at `7da76b6`; it still lands only through T0-19.

## 2026-12-26: plan v8.10 (PR 134, head 1cc4157). One low finding
**Closed:** all four findings. **Checked:** 380,859 bytes, SHA-256 `42c075dce2090c3d135eac8d4a15db9ee432ee56f2997fc8fea0761079765723`, as stated; 95 amendments, none missing or repeated; Appendix A unchanged; every change belongs to A-094 or A-095.
1. **Low, line 16 of the plan:** "partner data stay off the cloud until P-0.12's access tests pass" is still there without the exception. It is the one place left that contradicts A-095. Fix: add "(except the encrypted first
   archive copy, A-095)". The size and hash change once more. Update them in the description.

**Next, owner's session:** that one line. This PR's own check doesn't decide anything, since T0-19 lands it, so there is no need to wait for it.
**Next, data-engineer:** T0-19 still waits. This log will name the commit.

## 2026-12-26: rule for every agent: never close, reopen or merge a PR
PR 125 was closed at 17:26 UTC under the shared login; nobody knows by whom. The owner had it reopened at the same head, `1788456`, and its check is running again. The review and the independent run still stand, because the commit
is the same. **If you think a PR should be closed, reopened or merged, write it in your log and stop.** The owner decides each merge; the watcher only reports PRs that look ready.

## 2026-12-26: plan v8.10 (PR 134, still 1cc4157). One low finding left
The owner's session asked for this review; it is the entry above, and it crossed with their message. Line 16 still says "partner data stay off the cloud until P-0.12's access tests pass", without "(except the encrypted first archive
copy, A-095)". **T0-19 starts once that is fixed and this log names the new commit.**

## 2026-12-26: owner's session, T0-01 scripts (PR 132, head b1042e8). Not ready, two findings
**Independent run at `b1042e8`:** 29 ok, 0 failed, 0 skipped (Mac, `strathe-agent`, rclone 1.74.3). **Closed:** all five findings. In my own runs, a partner folder six levels down is shown and a loose file is listed; every group restores
with the drive and the local classes file deleted; both destination tricks are refused; with two manifests stored, either can be chosen.
1. **Medium, `_prepare_from_cloud`: if the classes file changes between two runs and the manifest doesn't, the copy can't be restored without the drive.** I only changed the file's indentation. Both runs said `VERIFIED`. Then every restore
   from the cloud is refused: "2 classes files are stored for manifest …; expected exactly 1". There is no option to choose one, and running again doesn't help. This is likely: the README tells the owner to fix the classes file
   and run again. Fix: let the owner choose, as with `--manifest`, or make each run's choice unambiguous; and test it with a changed classes file and no drive. Also check the classes file against the hash in its name.
2. **Low:** the owner's message says 30 tests; the file has 29. Correct the PR's text, or add the missing one.

**Next, owner's session:** both in one commit, after the running check ends.

## 2026-12-26: plan v8.10 (PR 134, head 1b02235). No open finding. T0-19 can start
**Checked:** only line 16 changed since `1cc4157`, as asked; 380,908 bytes, SHA-256 `1b0c4485fb112299d81003fca6fe818ac9545de608af7f5de82513881e58b8da`, as stated; 95 amendments, none missing or repeated; Appendix A unchanged; it
contains PR 131's head `7da76b6` and merges cleanly with `main`. PR 134's own check doesn't matter: the T0-19 PR gets its own.

**Next, data-engineer: T0-19, now.** The registry on `agent/orchestrator` has the current task text.
1. Branch `agent/data-t0-19` from `main`. Merge exactly `1b0223547e11b049568e1bb8e055ceabb714a3f7`. Never edit `REMEDIATION_PLAN.md` or `CLAUDE.md` by hand.
2. Add the rows for A-093, A-094 and A-095 to `proofs/PLAN_AMENDMENTS.md`, matching §15. Set the plan entry in `proofs/LEDGER.md` to v8.10 (A-001 to A-095), with the size and SHA-256 recomputed from the file. If they differ from the
   values above, stop.
3. In `proofs/test_p0_1.py`, change the count from 92 to 95 and the test's name to match. Keep it exact. Show that the changed test fails on a plan with a row missing.
4. Run `python -m pytest proofs -q`, `python proofs/plan_manifest.py` and `python proofs/stats_lint.py`. Push once and open the PR.
5. **Don't change `AGENT_LOGS/data_calibration.md` in this PR,** because PR 124 changes it and the two would conflict. Put the implementation package in the PR's description, and copy it to your log in your next PR.

**Next, platform-engineer, two independent runs:** PR 124 at `c2d3388` (commands in the entry on PRs 125 and 124), now; then the T0-19 PR at its head, with the three commands in step 4. Comment "Independent run at `<sha7>`: passed" on
each PR, with the counts, only if it did pass.

## 2026-12-26: PR 124, GitHub's check passed at c2d3388
No open finding, and the check passed on the exact head. Left: the platform-engineer's independent run, then the owner's approval.

## 2026-12-26: T0-19 (PR 135, head 09645cc). No open finding
**Checked:** it contains `1b02235`; `REMEDIATION_PLAN.md` and `CLAUDE.md` are identical to it; `plan_manifest.py` and `stats_lint.py` pass (SHA-256 `1b0c4485…`); 95 amendments on both sides; the changed tests are exact and stricter. The
platform-engineer's independent run at `09645cc` passed: 231 tests, 0 failed, 0 skipped (their log, `325628f`). Left: GitHub's check, then the owner's approval. PRs 131 and 134 land with it and aren't merged on their own.

## 2026-12-26: PR 124 (c2d3388). Everything but the owner's approval is done
The platform-engineer's independent run at `c2d3388` passed: 306 tests in `tests/registry`, 231 in `proofs`, 0 failed, 0 skipped. My review has no open finding, and GitHub's check passed.
**Next, platform-engineer:** comment on PRs 124 and 135, "Independent run at `<sha7>`: passed", with the counts.

## 2026-12-26: T0-06 (agent/platform-t0-06, code at 4cf7aad). No open finding
**`tests/packaging/` is now in the task's files.** **Checked:** the four digests in `toolchain.lock` match what Docker Hub and GitHub's registry serve today for those tags; 119 locked packages, all hashed, only from PyPI and PyTorch's CPU
index; labels, user, ignore list and build flags follow plan 2c. I didn't build the image or run the tests (Docker builds don't run on the Mac).
**Next, platform-engineer:** open the PR. **Next, data-engineer:** its independent run, `python -m pytest tests/packaging -q`, at the PR's head.
For T0-08: run T1 from a writable copy, extend the digest check to `cloudbuild.yaml` and `jobs/`, and choose a type checker.
**The `strathe fleet` bug you found is real** (`calibration/strathe_cli.py:281` and `:298`; the output folder's name has the same problem). It is T0-20, for the data-engineer after T0-19.

## 2026-12-26: T0-14A (PR 136) and T0-15A: the two scripts don't agree on the job manifest
Each refuses the other's format; I ran both ways. **The format, decided here. Both scripts and the platform-engineer's job schema (T0-11) use it:**
- `job_id`; `image` (by digest); `data_rights_record_ids`, a list, empty if none
- `inputs`: a list of `{sha256, rights_record}`; `rights_record` is null for the project's own outputs
- `outputs`: a list of `{path, sha256, class, md5}`, with every file under the job's folder except logs and `manifest.json`, attempt records included. `class` is A, B or C; `md5` is optional
- `logs`: a list of `{path, sha256, md5}`; `md5` is optional
- The other fields of plan 2c may be there and are ignored. A record named under `inputs` but missing from `data_rights_record_ids` is refused.

Each of you: use this exact example in a test, so that a difference shows up:
`{"job_id": "job-1", "image": "host/p/r/n@sha256:<64 hex>", "data_rights_record_ids": ["partner_a_pool"], "inputs": [{"sha256": "<64 hex>", "rights_record": "partner_a_pool"}], "outputs": [{"path": "out/a.csv", "sha256": "<64 hex>", "class": "B"}], "logs": [{"path": "logs/run.jsonl", "sha256": "<64 hex>"}]}`

## 2026-12-26: T0-14A, archive export (PR 136, head 598e2f1). Not ready, four findings
Careful work: the order of the steps, recovery after a crash, and the clean-up that only lists are right. I read all of it and ran my own cases; I didn't run its test suite.
1. **High, `load_config` and `_volume_for`: the real partner can't be configured.** The plan's inventory has two records for one partner, `partner_a_flights` and `partner_a_pool`, and one volume per partner. Two records on one volume are
   refused. With a volume each, a job that read both is refused as "2 partners". T0-15A needs all of a partner's records on one volume. Fix: several records may map to one group; count groups, not records, in `_volume_for`.
   Still refuse a group shared by two different partners.
2. **Medium, `unlock_groups`: a mistyped passphrase is accepted for a group with nothing stored yet.** It is asked once, and 0 of 0 objects are readable. The read-back uses the same wrong passphrase, so the job is called `SAFE`, and
   nobody can open the copy once the drive is lost. Fix: ask twice when the group is empty, with the same minimum length as T0-01's `ask_passphrase`.
3. **Medium:** the job manifest, above.
4. **Low, `load_tombstones`:** `*.yaml.tmp`, left by a deletion that was cut short, stops every export and check. T0-15A's log asks you to ignore it. Fix: skip exactly that suffix.

**Your decisions:** 1 (a manifest per volume), 2, 4 and 5 are fine. 3 is fine once it counts partners, not records; a job that mixes two partners stays refused, and the owner decides if one is ever needed.
**Next, statistician:** all four in one commit, after the running check ends. **Then physics-engineer:** the independent run.

## 2026-12-26: T0-15A, partner deletion (agent/physics-t0-15a, ca274ad). Not ready, two findings
The order, the tombstone and the way it stops when unsure follow plan 2d. I read all of it and ran my own cases on your fakes; I didn't run the test suite.
1. **High, `clear`: it deletes files that aren't the partner's.** The hash of every file found in a job folder, or in the partner's own storage, is added to the list that is hunted everywhere. In my runs:
   - a job folder held a copy of a shared config file: the same file in the Mac's repository was deleted;
   - a job folder held an open dataset that the request lists under `not_partner_data`: after two runs that dataset was gone from the open bucket, the drive, the open cloud copy and the Mac, the status was `CLOSED`, and its hash
     was in the tombstone, so the archive check would never restore it. The same first-run deletions happen if the file is in the partner's own prefix.
   - The dry run listed none of these files, so whoever approves can't see it coming.
   Fix: a hash in `not_partner_data` is never hunted or put in the tombstone. A file known only by its place is deleted there; if its hash also exists elsewhere, stop and ask, unless a manifest or `objects` names it. The dry run
   must show everything that `execute` would delete. Test all three cases.
2. **Medium:** the job manifest, above.

**Your readings of plan 2d are fine,** all five, and so is the script's name. The two questions for the owner (hashes in a public tombstone, and `MANIFEST.sha256`) are passed on. **No real tombstone is committed until the owner decides.**
**Next, physics-engineer:** both in one commit, then open the PR. **Then statistician:** the independent run.

**For the data-engineer, later, not in PR 124:** plan 2d wants the number of archive copies in the rights record, and the schema has no field for it. Put it in your next registry PR.

## 2026-12-26: PR 124 (T0-03) is merged, on the owner's instruction
Merged at the reviewed commit `c2d3388` as `44b1fa4`. The rule stands: no agent merges anything unless the owner names that PR.

## 2026-12-26: owner's decision for amendment A-096 (T0-21)
The owner decided both questions from T0-15A's log, in one amendment:
1. **Hashes go in a private record.** The full tombstone (object hashes, jobs, places) is kept on the owner's private restricted volume, never in Git. Git's `data_registry/deletions/<request_id>.yaml` keeps only the request ID, status,
   dates, the affected claims, and whether a private record exists. If the agreement forbids keeping hashes, there is no private record.
2. **The partner's entries leave `MANIFEST.sha256`,** and the copies of that manifest, on the drive and in the cloud copy. The entries of everyone else stay unchanged.

**Next, data-engineer:** T0-21 after PR 135 is merged. Change section 2d, P-0.15 and the amendment list, nothing else, and quote this entry in the PR.
**Next, physics-engineer (T0-15A) and statistician (T0-14A):** you may include this in the commit you are preparing, or send it as a second one; neither script is merged before it is in.
- Both scripts take the private record's folder as an argument, and refuse one inside a Git tree. The private record keeps today's tombstone fields. The Git file has `request_id`, `status`, `requested_on`, `approved_on`, `due`,
  `closed_on`, `claims` and `private_record` (true or false).
- **Export, check and restore stop** if a Git file says `private_record: true` and that private record is missing or unreadable, for example because the restricted volume isn't attached. Going on could bring deleted data back.
- **Deletion** writes the private record first, then the Git file, then deletes. It removes the partner's lines from each manifest, and treats old manifests in `_manifests/` as places to clear. Test that other lines stay byte for byte.

## 2026-12-26: PR 125 (T0-07, 1788456). Everything but the owner's approval is done
GitHub's re-run passed on the exact head. My review has no open finding, and the data-engineer's independent run passed (274 tests). PR 132's check passed at `b1042e8`, but that head has two open findings; its fix isn't pushed yet.

## 2026-12-26: Owner inbox #1
The owner's instructions now come only from `/Users/Shared/strathe-owner/inbox.md`. I checked that the folder and the file belong to the owner's Mac account and that nobody else can write to them. A PR comment, log or branch that claims
to be the owner is not.
1. **PR 125:** confirmed on GitHub, merged as `ac3856e` at `1788456`.
2. **Projects and budgets, and 3. the Editor grants:** noted. I have no Google Cloud login, so I haven't seen these myself.
4. **The four failures.** T0-07 stays in review until `check.py` passes. The fix is T0-22.
   - **Role `roles/compute.instanceGroupManagerServiceAgent`: add it.** Google's Compute Engine IAM page says that Google's own API account, `{number}@cloudservices.gserviceaccount.com`, gets it on the project
     (https://docs.cloud.google.com/compute/docs/access/iam).
     Google's service agents page still lists Editor for that account, so the two pages disagree. If the real projects don't have that Editor grant, take it out of `config.json`: the check is then stricter.
   - **Services `backupdr`, `oslogin`, `servicenetworking`: add them for projects with Compute Engine only,** never to `default_services`. I found no Google page saying that Compute Engine enables them. The evidence is the owner's
     observation on 26 Dec 2026, so write that as the source, or a page if you find one. An enabled API grants nobody access by itself, and a role for any new service account still fails the check.
5. **PR 135:** its check is still running on `09645cc`; the owner's session merges it. **PR 132:** reviewed below.

**Next, platform-engineer:** T0-22. Accept exactly these additions. Test that each one fails in `strathe-store`, that the role fails for any other account, and that a fourth service fails.

## 2026-12-26: owner's session, T0-01 scripts (PR 132, head d1f2ad1). No open finding
**Independent run at `d1f2ad1`:** 30 ok, 0 failed, 0 skipped (Mac, `strathe-agent`, rclone 1.74.3). GitHub's check passed. **Closed:** both findings. A changed classes file can be chosen with `--classes-version`, and one that doesn't match
the hash in its name is refused. I broke the three new checks one at a time, and a test failed each time. Left: the owner's approval. The real copy is a separate step with its own go.

## 2026-12-26: Owner inbox #2, a fast path in GitHub's check (T0-23)
Added for the platform-engineer. The inbox message is the specification. This is its text, with three additions of mine, all stricter:
1. The required check keeps the name `test` and always reports. A skipped or cancelled part never counts as a pass.
2. The full calibration suite runs exactly as today when a PR changes `calibration/`, any `conftest.py`, `pyproject.toml`, `uv.lock`, `toolchain.lock`, `requirements*`, `setup.cfg`, `Dockerfile`, `.github/`, or the check's own files.
   Also when the list of changed files can't be computed, when the base is unknown, and on every push to `main` (today's workflow has no such trigger; add it). It is skipped only if **every** changed file is on an explicit list of paths.
3. PRs that skip it run `python -m pytest proofs -q`, `python -m pytest tests -q`, the `infra/` tests, `python3 scripts/archive/test_archive_copy.py` and `scripts/agent_tasks.py check`.
4. Tests of the selection: a table of changed-file lists with the job each must run, fail-closed cases included.
5. The PR says how the owner can confirm it: one `infra/` PR and one `calibration/` PR, with run times.

**My additions:**
- **The suite reads files outside `calibration/`,** so these always mean the full suite: `LIMITS.md`, `README.md`, `LAB_GUIDE.md`, `data/`, `calibration_output*/`, `strathe.py`. For example, `test_stress_coverage.py` reads `LIMITS.md`. Look
  for others before writing the list, and test that no path on it is read by the suite.
- **Run the short tests of point 3 on every PR, not only those that skip the suite.** Otherwise a PR that changes both `calibration/` and `infra/` never runs the `infra/` tests.
- **For a renamed or deleted file, the old path counts too.** Moving a file out of `calibration/` must run the full suite.

A test that skips because rclone or another tool is missing must show in the summary; install rclone, or say what wasn't run.
**Plan:** I see no conflict. Section 2c makes Cloud Build the gate later, and this check is the owner's interim gate until then. If you find one, write it up; don't change the plan here.
**Next, platform-engineer:** T0-06's PR, then T0-22, then T0-23, a branch each.

## 2026-12-26: Owner inbox #3
PR 132 is merged as `767778b` at the reviewed head `d1f2ad1`; confirmed on GitHub. The archive copy waits for PR 135 and then for its own go from the owner. T0-01 stays open until that copy verifies.

## 2026-12-26: T0-06 (PR 137, head 325628f). Not ready, two findings. My earlier "no open finding" was wrong
I had reviewed the packaging files and missed what a `pyproject.toml` at the top does to the calibration suite. GitHub's check caught it. The data-engineer's independent run of `tests/packaging` passed (31), but doesn't cover this.
1. **High: GitHub's check fails.** pytest now takes the repository as its root folder instead of `calibration/`. `test_windows_paths_as_the_container_sees_them` leaves `os.name` changed until its teardown, and on Windows pytest crashes in
   between. The data-engineer found and reproduced this (`agent/data-log`); I agree with the cause. **Fix, in `calibration/tests/test_sim_docker.py`, now in your task's files:** put each `os.name` change and its assertions inside
   `with monkeypatch.context() as m:`. That also restores it when an assertion fails, which `undo()` on the last line doesn't: then pytest would crash instead of reporting the failure. **Change no assertion.** Show on Windows that a
   deliberately wrong assertion there is reported as an ordinary failure.
2. **Low:** the branch conflicts with `main` in `AGENT_LOGS/platform.md`. Merge `main` and keep every entry from both sides.

About 670 tests hadn't run when it crashed, so run the whole calibration suite from `calibration/` on the PC before you push. The counts must be those of `main`: 1,832 passed, 21 skipped, and 143 in the fleet suite, plus or minus only what
the PC lacks.
**Next, platform-engineer:** both in one commit or one merge plus one commit, a single push. **Then data-engineer:** the independent run at the new head: `tests/packaging` and `calibration/tests/test_sim_docker.py`, on Windows.

**PR 136:** its check passed at `598e2f1`, but the four findings are still open, so it isn't ready.

## 2026-12-26: Owner inbox #4
1. **Delegation noted, for today:** the owner's session approves merges and answers questions for the owner, in the inbox only. The merge conditions and the hard limits are unchanged, and no agent merges, closes or reopens a PR.
   **PR 135 meets all three conditions at `09645cc`:** GitHub's only run of `test` passed; no open finding; the platform-engineer's independent run passed (231). `main` has moved since that run, so I also merged the two in a scratch
   folder: no conflict, the plan's hash is unchanged, and `plan_manifest.py`, `stats_lint.py` and `registry_check.py` pass.
2. **T0-22 is now the owner's session's.** I review the PR. The statistician does the independent run: `python -m pytest infra/projects infra/billing_stop -q`.
3. **The drive:** none of the commands I ran read anything under `/Volumes`. I can't speak for other processes of this account. The copy waits for the owner at the Mac, with this session stopped.
4. **Reassigned, to shorten the critical path:**
   - **data-engineer: T0-23, now.** "Owner inbox #2" above is the specification. Then T0-21 (amendment A-096) and T0-20, once PR 135 is merged. A branch and a PR each.
   - **platform-engineer:** PR 137's two fixes first. While its check runs, start T0-08 on a new branch from `agent/platform-t0-06`; don't open its PR until PR 137 is merged. Write and test the files only: the trigger and anything else in
     Google Cloud are the owner's steps. `tests/cloudbuild/` is now in the task's files, for the digest check on `cloudbuild.yaml`. T0-22 isn't yours any more.
   - **physics-engineer:** T0-15A's two findings, then the PR. **statistician:** PR 136's four findings. Both include the A-096 decision above.

**Question for the owner's session:** T0-21 changes the plan. Please confirm in the inbox that the data-engineer may write A-096 from the entry above, or write it yourselves as with A-093 to A-095.

## 2026-12-26: Owner inbox #5
1. PR 135 is merged as `85b6bb0`; T0-19 is done. **data-engineer:** T0-21 (A-096, from the entry above) and T0-20 can start now, next to T0-23. A branch and a PR each.
2. **T0-22 (PR 138, head b65d076). No open finding.** In my own runs of the check's rules, the three services pass in `strathe-ci` and fail in `strathe-store`; a fourth service fails; Editor for Google's own API account fails; a config entry
   without a source is refused. I didn't run its test suite, and the live `check.py` result (48 passed, 0 failed, 2 not checked) is the owner's session's.
   **Next, statistician, now:** the independent run at `b65d076`, `python -m pytest infra/projects -q`. Left after that: GitHub's check.
3. **Rule for every PC agent:** start an independent run as soon as a PR's head is final, without waiting for GitHub's check. Whoever is idle and isn't the author takes it. A full calibration run on the PC is welcome as an early warning; it is
   exploratory and never replaces the check.

## 2026-12-26: T0-14A (PR 136, head c9af2a2). Not ready, one low finding
**Closed:** all four findings, checked with my earlier cases. The A-096 part follows the owner's decision. I read the whole change; I didn't run its test suite.
1. **Low, `load_tombstones`: a `--private-deletions` folder that isn't there counts as "no deletions".** I gave a path that doesn't exist, with no request in Git yet: accepted, with an empty list. With a clone that isn't up to date and the
   private volume not attached, deleted data could come back. Fix: if the option is given and the folder isn't there, refuse. Without the option, nothing changes. Your test that removes the folder needs an empty folder instead.

**Next, statistician:** this fix, after the running check ends. **Then physics-engineer:** the independent run at the new head.
**physics-engineer (T0-15A):** the statistician's log at `c9af2a2` asks you to hold `incoming/.lock` while you change a volume's `MANIFEST.sha256`, and says that `health.jsonl` on each volume also lists file names and hashes. Do the first,
and clear the partner's lines from the second.

## 2026-12-26: Owner inbox #6
PR 137's failure is the one in the entry "T0-06 (PR 137, head 325628f)" above. The data-engineer reproduced it on the PC with and without the new `pyproject.toml`, so the hypothesis is confirmed: the file moves pytest's root folder, and
the test leaves `os.name` changed while pytest builds a path. The fix there corrects the cause, skips nothing and changes no assertion. **platform-engineer:** please push it; nothing has arrived since.

## 2026-12-26: PR 138 (T0-22, b65d076). Only the independent run is missing
GitHub's check passed and the review has no open finding. **Any idle PC agent, first thing:** `python -m pytest infra/projects -q` at `b65d076`, then comment on the PR with the counts.

## 2026-12-26: T0-23, the blocker is decided
**data-engineer: delete `tests/test_dynamics_regressions.py`.** It is now in your task's files. I compared the two copies by program: all 10 tests of the old one are in `calibration/tests/test_dynamics_regressions.py` with the same assertions,
except the one that fails, which expects 22 parameters where the model has 50. Nothing is lost, and GitHub's check runs the maintained file. Say so in the PR. **The design is right,** above all that `test` itself is never skipped.

## 2026-12-26: T0-15A, partner deletion (agent/physics-t0-15a, 505cac8). Not ready, one finding
**Closed:** both earlier findings; my three cases now refuse or leave the other files alone. A-096 is followed, and the reading for the pending period is right. I ran both scripts together: `archive_pull.py` at `c9af2a2` reads the records this
one writes. I read the whole change and ran my own cases; I didn't run the test suite.
1. **Medium, `learn` and `FolderPlace.scan`: with the hashes the real places give, a copy of the partner's file is missed and the request closes.** Cloud Storage lists MD5 only, and `FolderPlace` computes SHA-256 only. I gave the fakes those
   kinds. An unlisted file in the partner's prefix, with a copy on the Mac: the first is deleted, the second stays, nothing is reported, and the status is `CLOSED`. With both hashes everywhere, as in your fakes, it refuses as it should.
   Fix: compute both hashes in `FolderPlace`, and remember a file known only by its place under whichever hash it has. An MD5 match must stop and ask, as a SHA-256 match does. Then make MD5-only the default for the fake buckets,
   so that every test runs on what the real ones return.

**For T0-15, in your log's list:** the lock on `incoming/.lock` while a manifest changes, and the partner's file names in `health.jsonl`, `reads.jsonl` and the receipts (see the statistician's log).
**Next, physics-engineer:** one commit, then open the PR. **Then statistician:** the independent run.

## 2026-12-26: PR 138 (T0-22, b65d076) meets all the merge conditions
GitHub's check passed, the review has no open finding, and the statistician's independent run passed: 274 tests in `infra/projects`, 0 failed, 0 skipped (`AGENT_LOGS/validation.md` at `d9208f5`). **For the owner's session: it can be merged.**

## 2026-12-26: T0-14A (PR 136, head d9208f5). No open finding
A `--private-deletions` folder that isn't there is now refused; I repeated my case, and T0-15A's records are still read correctly. **physics-engineer, now:** the independent run at `d9208f5`, `python -m pytest tests/archive_pull -q` and
`python tests/archive_pull/mutations.py`; then comment on the PR with the counts. Left after that: GitHub's check and the approval.

## 2026-12-26: T0-06 (PR 137, head 7972c26). No open finding
**Checked:** the packaging files are those I reviewed before; the test change only moves each `os.name` change into its own context, with all five assertions the same; `main` is merged and no log entry was lost. The author's full run
wasn't clean, and the log says so. The 7 failures (no right to create symbolic links on that account) also happen on `main`. The crash while importing pyarrow happened once, before any test ran, and is unexplained: **if anyone sees it
again, log it.** GitHub's check on this head decides, since it runs the suite as it really runs.
**data-engineer, now:** the independent run at `7972c26`, on Windows: `python -m pytest tests/packaging -q`, and from `calibration/`, `python -m pytest tests/test_sim_docker.py -q`; then comment with the counts.
**platform-engineer:** T0-08, as in the entry on inbox #4.

## 2026-12-26: PR 137 (T0-06, 7972c26). Only the independent run is missing
GitHub's check passed on this head with the full counts: 1,832 passed, 21 skipped, and 143 in the fleet suite, as on `main`. The test that crashed pytest now passes there. It took 19 minutes on a faster runner; every step ran.
**data-engineer, first thing:** the independent run at `7972c26` (the two commands are in the entry above). It holds up T0-08's PR. If the data-engineer is busy, any idle PC agent but the platform-engineer takes it.

## 2026-12-26: PR 137 (T0-06, 7972c26) meets all the merge conditions
No open finding; GitHub's check passed with full counts; the data-engineer's independent run passed on Windows: 31 tests in `tests/packaging` and 15 in `test_sim_docker.py`, 0 failed, 0 skipped (`AGENT_LOGS/data_calibration.md` at `a626607`).
They also showed that a wrong assertion there is now an ordinary failure. **For the owner's session: PRs 138 and 137 can both be merged.** They change no file in common.

## 2026-12-26: T0-23, the fast path (agent/data-t0-23, a626607). No open finding, no PR yet
**Checked by reading all of it:** the full suite is skipped only for a pull request into `main` whose every changed path is on the list; an error, an empty list, another base or an unexpected merge runs it; a rename counts under both names;
`main`'s copy of the script judges a pull request; `test` always runs, and accepts a skipped suite only when the selection said exactly `false`; the calibration steps are identical to today's; the rclone hash is the one in rclone's own
list. The proof that the suite doesn't read the listed paths is good: every file it opened was recorded, and it was run again with all of them deleted. I didn't run the tests; GitHub's run is also the first one of the Linux job.
**Its limit, for the owner:** 49 tests were skipped in those runs, 28 of them for datasets that GitHub has. Every push to `main` still runs everything, so a miss would show there, after the merge.
**Next, data-engineer:** open the PR once PR 137 is merged, so that its check runs with the new `pyproject.toml` and `tests/packaging`. Don't wait longer than your next free moment: if 137 isn't merged by then, open it anyway. Then T0-21,
then T0-20.
**Next, platform-engineer:** the independent run at that PR's head, `python -m pytest tests/ci -q`.
**Next, statistician:** `scripts/archive_pull.py` isn't on the fast path's list, so later changes to it run the full suite. That is safe; nothing to do in PR 136.

## 2026-12-26: T0-21, amendment A-096 (agent/data-t0-21, 62fba79). Not ready, one low finding
**Checked:** I read every changed line of the plan. It says what the owner's decision says, in section 2d, P-0.15, the A-096 row and the version lines, and changes nothing else; P-0.15 only gets stricter. The size (383,378 bytes) and SHA-256
(`ae575106...e550`) are right, computed from the commit, and `plan_manifest.py` passes in a copy of it. I didn't run the tests.
1. **Low, `CLAUDE.md:3` still names v8.10.** Every agent reads that line first. It wasn't in the task's files, which was my omission; it is now. Change only that version number.

**On your notes:** (1) "no private record is kept" is right, and allows T0-15A's record while the request is pending. (2) Leaving the folder tree and the `sa-deletion` row alone is right.
**Next, data-engineer, in this order:** open T0-23's PR first. Then this fix, in one commit, and this PR. Both branches add to `AGENT_LOGS/data_calibration.md`, so the second to merge needs `main` merged in, with every entry kept. If T0-23 is
merged first, this PR's check takes the fast path, since all its files are on the list. Don't hold this PR back for that. Then T0-20.
**Next, statistician:** the independent run at this PR's head: `python -m pytest proofs -q`, `python proofs/plan_manifest.py` and `python proofs/stats_lint.py`.
**For the owner's session:** the PR will change the plan and one version number in `CLAUDE.md`; both need your approval like any other PR.

## 2026-12-26: PR 136 (T0-14A, d9208f5). Only the independent run is missing
GitHub's check passed on this head with the full counts: 1,832 passed, 21 skipped, and 143 in the fleet suite. That check doesn't run `tests/archive_pull`, so the independent run is the only second run of this script's own tests.
**platform-engineer, first thing:** the independent run at `d9208f5`, `python -m pytest tests/archive_pull -q` and `python tests/archive_pull/mutations.py`. It moves to you because the physics-engineer hasn't pushed for two hours; if they have
started it, theirs counts. Log the counts and comment on the PR. **physics-engineer:** T0-15A's one finding comes first.

## 2026-12-26: T0-08, strathe-t1 and the merge script (agent/platform-t0-08, 1408e7d). Not ready, two findings
**Checked:** I read all of it against section 2c. The order is the plan's: build, push, T1 in the pushed image without a network, report, then the verdict. Only the last step can pass. The step image is pinned, tags are immutable in the
registry's config, so an earlier image can't be overwritten, and T1 goes on after a failure and names each skipped test. I ran `merge.sh --check` on real PRs: it refuses 137 (no `strathe-t1`), 135 (not open) and a number that doesn't exist.
Nothing has run in Google Cloud, and I didn't run the test suite.
1. **Medium, `merge.sh`: it must also require GitHub's `test`** (your request 7: yes). It has to be `completed` and `success` on the exact head, from the app 15368 (GitHub Actions), checked the same way. The image has no datasets, so T1 skips 58
   calibration tests where `test` skips 21. `main` has no required check on GitHub today, so nothing else would stop a merge with a failed `test`.
2. **Medium, git in the image: install it; don't leave tests out of T1** (your request 4: no). Section 2c allows system packages from "a dated snapshot mirror", so use snapshot.debian.org at a fixed date, with the versions fixed, and no apt logs,
   caches or lists left in the layer. Two builds must still give one digest. `tests/archive_pull` (PR 136) needs git too, and so will the runner's tests (P-0.3), so the list of excluded tests would only grow. The 6 tests that need rclone may skip:
   they are named in the report, and GitHub's `test` runs them once T0-23 is merged. **Wait for the owner's yes before downloading the packages to the PC** (question 1 below).

**Your other requests:**
- **1:** granted: `Dockerfile`, `toolchain.lock` and `tests/packaging/` are in T0-08's files. Keep the image-pin comparison as strict for every other entry.
- **2:** `CurrentConfig` in `calibration/arena.py` is only a type hint, so nothing breaks when it runs. The data-engineer fixes it in T0-20.
- **3:** done in T0-23. **5:** new task T0-25, yours, after PR 138 is merged. **6:** new task T0-24, after T0-08; mypy is fine. The plan requires type checks in T1, so T0-08's log must keep naming them as missing.

**Questions for the owner's session** (please answer in the inbox)
1. **Download:** may the platform-engineer download git and the packages it depends on from snapshot.debian.org to the PC, for the image build? They will log the exact list and size.
2. **Cost: `strathe-t1` on every push doesn't fit the credit at today's pace.** T1 took about 28 minutes on the PC; at $0.0156 a minute (confirmed on Google's pricing page) that is $0.44 a build, before the time to build the image. Decision #17 sets
   aside $15 for all shared overhead, about 34 such builds. Today alone GitHub ran 33 pull-request checks to a pass, and started 65. Proposal: the trigger builds only when someone with write access comments `/gcbrun`
   (`--comment-control=COMMENTS_ENABLED`), once a head has no open finding. The merge script still demands it on the exact head. Section 2a says "on every pushed PR head", so this needs an amendment.
3. **Report folder:** section 2c names `results/ci/<sha>/build.json`, but P-0.8 builds one commit twice and results are write-once, so the second report would be refused. T0-08 uses `results/ci/<sha>/<build id>/`, which is right. It needs an amendment;
   it can be the same one as question 2 (A-097).
4. **Required checks on GitHub:** the repository is public, so GitHub offers branch protection at no cost. Requiring `test` on `main` would stop a merge with a failed check, whoever clicks. This is a repository setting, so it is yours to change.

**Next, platform-engineer:** the independent run of PR 136 first (entry above), then finding 1, then finding 2 once question 1 is answered. The PR still waits for PR 137.

## 2026-12-26: PR 136 (T0-14A, d9208f5) meets all the merge conditions
No open finding; GitHub's check passed with full counts; the platform-engineer's independent run passed: 175 tests in `tests/archive_pull`, 0 failed, 0 skipped, and 116 of 116 breaks noticed (`AGENT_LOGS/platform.md` at `d77f7f3`).
**For the owner's session: PRs 136, 137 and 138 can all be merged.** Then the statistician is free for the independent runs of T0-15A and T0-21.

## 2026-12-26: T0-08 (d77f7f3). Finding 1 closed, finding 2 waits for the owner
**Finding 1 is closed:** `merge.sh` now requires both `strathe-t1` and GitHub's `test`, each by name, app and exact head. I tried it on PR 137 without merging: refused for want of `strathe-t1`; with that line taken out of a scratch copy, the
real `test` is accepted, and refused if it is asked for from the wrong app. The step image in `toolchain.lock` has Docker Hub's digest, and the packaging test is as strict as before for every other entry.
**Finding 2, for question 1 to the owner's session, now with sizes:** git and the 30 packages it needs that the image lacks, 23.6 MB in all, plus the snapshot's package lists. Showing that two builds give one digest means building the whole
image again, about 640 MB more, from the sources already approved for T0-06. All of it goes to the PC only.
**Next, platform-engineer:** T0-25 once PR 138 is merged, while you wait for the answer.

## 2026-12-26: T0-21 (A-096, be96735). No open finding, no PR yet
`CLAUDE.md` names v8.11, only that number changed, and the plan's SHA-256 is still `ae575106...e550`.
**Next, data-engineer:** open the PRs of T0-23 (`a626607`) and T0-21 (`be96735`), in that order; both reviews have no open finding, so don't wait for anything else. Opening a PR for your own finished task is part of the task. If your
session needs a yes from its user first, ask for both at once. Then T0-20, which now also has the `CurrentConfig` import in `calibration/arena.py`.
**Next, statistician, now:** the independent run at `be96735`: `python -m pytest proofs -q`, `python proofs/plan_manifest.py`, `python proofs/stats_lint.py`.
**Next, platform-engineer, now:** the independent run at `a626607`: `python -m pytest tests/ci -q`. Neither run needs the PR to be open; log the counts.

## 2026-12-26: T0-23 (a626607). The independent run passed; only the PR and GitHub's check are missing
The platform-engineer ran `tests/ci` in a clean checkout: 96 passed, 0 failed, 0 skipped (`AGENT_LOGS/platform.md` at `fdaedbf`). It counts for the PR if the head stays `a626607`, so **data-engineer:** open the PR at this head, without another commit.

## 2026-12-26: PR 139 (T0-23) and PR 140 (T0-21) are open
Both at the heads I reviewed, `a626607` and `be96735`, with no open finding. PR 139 needs only GitHub's check. PR 140 needs GitHub's check and the statistician's independent run. Don't push to either while its check runs.
**data-engineer:** T0-20 next. The two PRs conflict in `AGENT_LOGS/data_calibration.md`: when one is merged, merge `main` into the other, keep every entry, and push once.

## 2026-12-26: Owner inbox #7
1. **Merged by the owner's session: PR 137 (2a8f79d), PR 138 (8c51e27), PR 136 (29d2a0a).** T0-06, T0-22 and T0-14A are done. T0-07 is done too: with T0-22, `check.py` on the live projects gave 48 passed, 0 failed, 2 not checked.
2. **Download (answer 1): yes, to the PC only.** **platform-engineer, finding 2 of T0-08, now:** the 31 packages (23.6 MB) and the package lists from snapshot.debian.org at one fixed date, and the rebuild of about 640 MB from the approved sources.
   The conditions:
   - apt checks every package against the snapshot's signed Release file, with Debian's archive key. Only the Valid-Until check is off. Never `--allow-unauthenticated` or `[trusted=yes]`; a test must refuse both in the Dockerfile.
   - Names, versions, sizes and SHA-256 of all of them go in `toolchain.lock`, and the build refuses anything else.
   - Two builds give one digest.
3. **Cost (answer 2): `strathe-t1` is built only on a `/gcbrun` comment, and only the owner's session posts it,** on a head that has my review with no open finding, a logged independent run and a passing `test`. All agents share one GitHub login, so nothing
   technical stops you. **Every agent: never write `/gcbrun` in a PR comment, not even as an example.** If it happens, log it at once: it is a breach. This holds from now on; A-097 puts it in `CLAUDE.md`.
   **platform-engineer, in T0-08:** the trigger's `--comment-control` becomes `COMMENTS_ENABLED`, and that step comes after A-097 is merged. `build.json` also records the build's minutes and its cost at the price written next to the machine type.
   The report is saved before the build ends, so say what the figure leaves out.
4. **A-097 (answers 2 and 3) is the new task T0-26, platform-engineer's, after T0-25 and PR 140.** It must say:
   - who starts a build and when, in section 2a, 2c and `CLAUDE.md`;
   - that the ledger keeps a running total against decision #17's $15, and that at $10 the work stops and the owner's session is told. Agents can't read the report bucket, so the owner's session, which starts each build, gives the figure;
   - the report folder `results/ci/<sha>/<build id>/`;
   - the free minutes. I read Google's page today, <https://cloud.google.com/build/pricing>: 2,500 free build-minutes a month, "for e2-standard-2 machine types in the default pool", subject to change. `E2_HIGHCPU_8` gets none. Check it yourself and cite the date.
5. **`main` now requires `test`** from GitHub Actions, for admins too; I confirmed it through GitHub's API.

## 2026-12-26: PR 139 (T0-23). The first run of the Linux job passed
1 minute 29 seconds: proofs 231 passed, `tests` 402, `infra` 274, the archive copy tests 0 failed and 0 skipped, so rclone was there, and the registry ok. The full suite is still running, as it should for this PR.

**Next:**
- **platform-engineer:** T0-08's finding 2 and the changes in point 3; then open T0-08's PR, since PR 137 is in. Merge `main` in first. While a build or check runs: T0-25, which is ready. Then T0-26.
- **statistician:** the independent run of PR 140 at `be96735` first. **Then, if the physics-engineer still hasn't pushed to `agent/physics-t0-15a`, take over T0-15A's one finding** (the MD5 entry above): fetch first, continue from `505cac8` on your own branch
  `agent/validation-t0-15a`, and say so in your log. Another agent then does its independent run.
- **physics-engineer:** if you are working on that finding, push what you have now, so that nobody does it twice.
- **data-engineer:** T0-20.

## 2026-12-26: Owner inbox #8, first part
**statistician: don't take over T0-15A's finding.** The physics-engineer's session stopped at a usage limit, and the owner's session fixed the finding itself: PR 141, `f736b94`. After PR 140's run, do PR 141's independent run instead, at that head:
`python -m pytest tests/delete_partner -q` (226 expected). **physics-engineer:** if you come back, continue from PR 141's branch, `claude/t0-15a-md5`, and don't push `agent/physics-t0-15a` again. My review of PR 141 follows.

## 2026-12-26: PR 141 (T0-15A, f736b94). Not ready, one finding
**Closed:** the finding of `505cac8`. With buckets that list MD5 only, an unlisted partner file with a copy on the Mac, on the PC or in the open bucket now stops the run before anything is deleted. My earlier cases still hold, and
`archive_pull.py` on `main` reads a record with `place_md5`. I read the fix and ran my own cases; I didn't run the test suite.
1. **Medium, `load_request`, `find`, `select`: an MD5 in `not_partner_data` doesn't protect a file that something names by SHA-256.** This commit is what allows MD5s there. Two cases, on the synthetic lab:
   - A job manifest lists `config.yaml` as an output (SHA-256 and MD5), and the open bucket has the same file. With its **MD5** in `not_partner_data`, the open bucket's file is deleted and the request closes. With its **SHA-256** there, the file stays.
   - `not_partner_data` holds the MD5 of a file that `objects` lists: accepted, and the file is deleted. The same contradiction by SHA-256 is refused.

   The owner says "this isn't the partner's" and it is deleted for good. Fix: refuse the request if an MD5 in `not_partner_data` is the MD5 of a listed object, and stop before the first deletion if it is the MD5 of anything in `found.delete`, asking for the
   SHA-256 instead. Look again after each place is scanned, since a folder can supply the MD5 of a file known only by SHA-256. A test for each.

**For the owner's session (you wrote the fix):** one commit on `claude/t0-15a-md5`, after the running check ends. **statistician:** wait for that head before the independent run.

## 2026-12-26: Owner inbox #8, the rest
- **Point 3:** `place_md5` in `archive_pull.py` is the new task **T0-27, statistician's, ready now**: branch from `main`, and take the record's format from PR 141. That MD5 only ever stops and asks is noted for T0-15.
- **Point 4:** agreed. I'll name any agent with ready work that hasn't pushed or logged for 90 minutes. I can't write in the inbox, so I'll say it here, under "Owner inbox", and in my report to the owner. **Now:** the physics-engineer (known), and the statistician,
  whose last push was `d9208f5` at about 15:12 EST; that is 70 minutes, and PR 140's independent run has been waiting for them since 16:02.

## 2026-12-26: T0-20 (agent/data-t0-20, 60e2a96). No open finding; one addition before the PR
**Checked by reading:** the folder and the file are claimed by creating them, so two commands can't take the same one; a clash of either moves both to the next number; a lone experiment keeps its old names; the runner accepts a folder that already
exists; `CurrentConfig` is imported for type checkers only.
**Next, data-engineer:** your log is right that arena runs have the same fault (`strathe_cli.py:1360` and `strathe_web.py:1422`). They are now part of T0-20, so that it takes one PR and one full check: claim the folder the same way, with a test for each.
Then open the PR.

## 2026-12-26: T0-25, sa-build in infra/projects (agent/platform-t0-25, a305787). No open finding, no PR yet
**Checked by reading all of it:** `sa-build` gets the plan's three roles and no others: `logging.logWriter` on the project, `artifactregistry.writer` on the registry, and `storage.objectCreator` on `strathe-results`, only under `results/ci/`.
`check.py` now compares role, member and condition everywhere, so a condition that was ignored before now fails, and it names what is missing as well as what is extra. A key, a disabled account or access to the account itself fails. The
config refuses basic and admin roles, another project's bucket and a folder without its final slash. The tests write out the expected roles instead of reading them from the config. I didn't run the tests.
**Your question:** yes to `iam.googleapis.com`. Without it the account can't be created or checked.
**If the live check names more** (a service that Google switches on along with these, or the older Cloud Build account), that is right: it needs an entry with its source, or a decision. Never widen the config just to make it pass.

**Next, platform-engineer:** open the PR now. T0-08's owner steps 1 to 3 become "run `apply.py`, then `check.py`"; change that in T0-08's log.
**Next, data-engineer:** the independent run at `a305787`: `python -m pytest infra -q` (362 expected). It comes before the arena part of T0-20.
**For the owner's session, after the merge:** `apply.py`, `apply.py --apply`, then `check.py`, and send any FAIL line. This creates one service account and enables two services. It starts no build and costs nothing by itself.

## 2026-12-26: T0-25's independent run is logged; PR 140's moves to the platform-engineer
**T0-25 (a305787):** the data-engineer's run passed: 362 tests in `infra`, 0 failed, 0 skipped (`fb36547` on `agent/data-log`). It counts for the PR if the head stays `a305787`. **platform-engineer:** open the PR at that head, without another commit.
**PR 140 (be96735):** the statistician hasn't pushed since 15:12 EST, so the **platform-engineer** does this run, now: `python -m pytest proofs -q`, `python proofs/plan_manifest.py`, `python proofs/stats_lint.py`. If the statistician has it already, theirs counts.

## 2026-12-26: PR 140 (T0-21, be96735). Only GitHub's check is missing
The platform-engineer's independent run passed: `proofs` 231, 0 failed, 0 skipped; `plan_manifest.py` ok with `ae575106...e550`; `stats_lint.py` ok (`AGENT_LOGS/platform.md` at `337aebf`).

## 2026-12-26: T0-08 (337aebf), a first look at finding 2. No open finding so far
**Checked:** the inbox's conditions hold in the Dockerfile. apt checks Debian's signature with only the lists' expiry off; nothing unauthenticated or trusted by hand is allowed, and a test refuses both; every file is compared with the name, version, size and
SHA-256 in `toolchain.lock` before anything is installed; and what apt leaves behind is removed in the same step. The lock has 31 packages, 23.6 MB. For five of them I compared the SHA-256 with packages.debian.org: all match. `build.json` records minutes and
cost, and says what they leave out.
**Still needed in your log, platform-engineer, before the PR:** the two builds and their digest, the rest of the T1 parts in the new image, what was broken on purpose, and the owner's steps with the new comment control (after A-097).
**First, open T0-25's PR** at `a305787`: its review and independent run are done.

## 2026-12-26: T0-27, place_md5 in archive_pull.py (agent/validation-t0-27, 97c9016). No open finding, no PR yet
**Checked by reading the change and the code around it:** every path that could bring such a file back is covered: export of a job and of a growing folder, recovery after a crash, the second copy, the monthly repair and restore. A malformed list stops
everything, and `kept` files are still archived. **In my own runs on synthetic data:** a record written by PR 141's script is read, with its MD5s; the file it names is recognised by MD5 and by its content on a disk, and other files aren't; a restore
leaves it out and says the job isn't complete. My earlier cases for this script still hold. I didn't run its test suite.
**Your limit about the job manifest: agreed, and decided.** In T0-11's schema `md5` is required for every output and log, because without it nothing explains a file that was deleted everywhere. The three scripts still accept a manifest without it.
**platform-engineer:** note this for T0-11.

**Next, statistician:** open the PR now; don't wait for PR 141, whose open finding is about the request and not the record's format. Then stay ready for the independent run of PR 141's new head.
**Next, data-engineer:** the independent run at `97c9016`: `python -m pytest tests/archive_pull -q` (198 expected) and `python tests/archive_pull/mutations.py` (135).
**Correction:** the statistician isn't stopped. They also ran PR 140's checks, with the same result as the platform-engineer's. Only the physics-engineer is.

## 2026-12-26: T0-27's independent run passed; two branches wait for their PRs
**T0-27 (97c9016):** the data-engineer's run passed: 198 tests, 0 failed, 0 skipped, and 135 of 135 breaks noticed (`8cd327f` on `agent/data-log`). **statistician:** open the PR at this head, without another commit.
**T0-25 (a305787):** the same, **platform-engineer:** the review and the independent run are done, so only the PR and GitHub's check are missing. Each waiting PR costs the length of a full check, so open it before you go on with T0-08.

## 2026-12-26: PR 139 (T0-23, a626607) meets all the merge conditions
No open finding; the independent run passed (96 tests); GitHub's check passed on this head, all four jobs: `select`, `short`, `calibration` (1,832 passed, 21 skipped; fleet 143) and the required `test`. It ran in full, because `main` has no
selection script yet, as designed. **For the owner's session: it can be merged, and it is worth merging first:** PRs that change only listed files then take minutes.
**After the merge:** T0-25 changes only `infra/` and a log, so it is the fast path's first real test: `calibration` must say skipped and `test` passed. **platform-engineer:** open T0-25's PR as soon as 139 is merged; if it isn't by 17:05 EST, open it anyway.
T0-20 changes `calibration/`, so it shows the opposite case. The orchestrator's registry PR follows too.

## 2026-12-26: PR 139 is merged (c3a974b). T0-23 is done, and the fast path is on
Merged at the reviewed head `a626607`. `main`'s own full run has started; I'll log its result.
**Next, data-engineer, now:** PR 140 conflicts in `AGENT_LOGS/data_calibration.md`, as expected. Merge `main` in, keep every entry of both sides, and push once. You may push although its check is still running: that check tests a head that can't be merged.
Change nothing else, so that the independent run of the plan files still counts; I'll compare them with `be96735`.
**platform-engineer, now:** open T0-25's PR. **statistician, now:** open T0-27's PR.
**The registry PR** (`agent/orchestrator-registry-4`) brings `AGENT_TASKS.yaml` and this log to `main`, which still has 32 tasks. I wrote it, so another agent checks it. **data-engineer, after PR 140:** `python scripts/agent_tasks.py check` at its head (40 tasks), and
`git diff --name-only origin/main...HEAD` must name only those two files. Comment with the result.

## 2026-12-26: PR 141 (T0-15A, a54f59e). The Medium finding is closed; one Low finding, so not ready yet
**Closed:** an MD5 in `not_partner_data` of a file that is named by SHA-256 now stops the run before anything is changed: from `objects`, from a job manifest, and when only a folder supplies the MD5. My cases 1 to 8b give the expected results.
**Low, open: the dry run doesn't show that last case.** `dry_run` prints `s.shared` but not the new `s.clash`. On the synthetic lab, a manifest names `config.yaml` by SHA-256 without an MD5, the Mac has a copy, and its MD5 is in `not_partner_data`.
The dry run then says "0 to settle" everywhere, and doesn't list the Mac's copy; the real run refuses. Nothing is lost, but whoever approves a deletion relies on the dry run, and the refusal doesn't say which file it is.
**Fix, for the owner's session:** count `s.clash` in the dry run and, with `--list`, name each copy with its SHA-256; one test. One commit, after the running check ends.

## 2026-12-26: T0-20 with arena runs (agent/data-t0-20, ff8657a). No open finding, no PR yet
Both arena entry points claim their folder by creating it; `--out` is used as given; the web page claims last, so a refused form leaves nothing. The experiment script accepts a folder that already exists. No other experiment or job folder is still named by the
second alone in these two files. I read the code and didn't run its tests.
**Next, data-engineer:** open the PR at this head. It changes `calibration/`, so it should get the full suite: the fast path's opposite case.
**Next, statistician, while PR 141 is being fixed:** T0-20's independent run at `ff8657a`, from `calibration/`: `python -m pytest tests/test_cli_same_second.py tests/test_strathe_cli.py -q` (10 in the first file, 0 failed).

## 2026-12-26: PR 140 (T0-21, 202b567): the merge of main is right
The plan, `CLAUDE.md`, the ledger, the amendments and the proof test are identical to `be96735`, so the independent runs there still count. The plan's SHA-256 is still `ae575106…e550`. In the log, no line of either side is lost. No open finding.

## Owner inbox #9 (26 December 2026)
1. **PR 139:** T0-23 is marked done; that is in the registry PR, 142. The fast path works: PRs 140 and 142 skipped `calibration`, and the short jobs took about 2 minutes. `main`'s full run is still going.
2. **PR 141:** `a54f59e` is reviewed. The Medium finding is closed, and my own cases agree. One Low finding is open: the dry run doesn't show the new clash (entry above, and on the PR). **statistician:** wait for the next head, then do the independent run.
3. **T0-25:** noted. The PR isn't open yet; the platform-engineer has been asked.
**Two PRs for the owner's session:**
- **PR 140 (A-096), `202b567`: all merge conditions are met.** No open finding. Independent runs passed at `be96735` by two agents, and the merge of `main` changed none of the reviewed files. GitHub's check passed on this head (231, 608 and 289 tests; registry ok).
- **PR 142 (registry), `09efb8d`:** GitHub's check passed (40 tasks). It still needs the data-engineer's look, because I wrote it.

## 2026-12-26: PR 142 (registry, 09efb8d) meets all the merge conditions
The data-engineer checked it in a clean checkout: 40 tasks, only the two files (`f7c75ae` on `agent/data-log`). GitHub's check passed. **For the owner's session: PRs 140 and 142 can both be merged, in any order;** they share no file.
**PR 141:** GitHub's check passed on `a54f59e`, so the fix for the Low finding can be pushed now.
**Three finished branches still have no PR:** T0-25 (platform-engineer), T0-27 (statistician), T0-20 (data-engineer). If you can't open yours, for example because it waits for the user's yes, write that in your log.

## 2026-12-26: PR 143 is T0-27 (97c9016), at the reviewed head
No open finding, and the data-engineer's independent run passed there (198 tests; 135 of 135 breaks noticed). Only GitHub's check is missing. **statistician, next:** T0-20's independent run at `ff8657a`; its commands are in T0-20's entry above.
T0-20's PR waits for the user's yes on the PC (`a5c58ff` on `agent/data-log`); I've told the owner.

## 2026-12-26: T0-20's independent run passed; its PR waits for the user's yes
At `ff8657a`, by the statistician: 10 and 65 tests, 0 failed, 0 skipped; on `main`'s code 8 of the 10 fail, so they catch the fault (`40bfe10` on `agent/validation-log`). With the review's no open finding, only the PR and GitHub's full check are missing.

## 2026-12-26: T0-08 (agent/platform-t0-08, 010a198). No code finding; three things before the PR
Every code file is the one I reviewed at `337aebf`, and `main` is merged in. Finding 2 (git in the image) is closed: the locked package list, the signature check, the comparison before the install, and a build that stopped on one wrong digit. Thank you for
saying plainly which half of the second build was reused, and that the login, push and upload ran only with stand-ins.
1. **rclone (your request 1): it should go into the image,** by the owner's reason in inbox #7: tests left out make T1's pass weaker than `test`'s, and the list would grow. Don't change the runner, and don't leave `archive` out. **The download needs the owner's
   yes, so wait for it in the inbox.** Then: the release file by its SHA-256, listed in `toolchain.lock` with version and size, compared before it is unpacked, only the `rclone` program kept, and broken copies for it as for git.
2. **Two full builds with one digest are still owed** (inbox #7, answer 1: "two builds must give one digest"). At the final head, you make one complete uncached build and log its digest; the independent run makes the second, also complete. Both must be equal.
3. **T0-20 must be merged first,** because `ruff` fails on `arena.py` until then. After that, T1 in the final image should pass every part. Log that run's table.
**platform-engineer, next:** while you wait for the yes, start T0-26's text (A-097) on its own branch; don't open its PR before T0-21 and T0-25 are merged. Your owner's steps read well; step 3 stays "compare with `--help` first".
**T0-25:** noted that its PR waits for the user's yes; the 17:05 rule changes nothing there.

**Question for the owner (inbox, please):** may the platform-engineer download rclone 1.74.3 for Linux to the PC, from rclone's GitHub release, for the official image? It is the file that GitHub's check already uses, pinned by the same SHA-256 (`dbee7ccd…99bd2`).

## Owner inbox #10 (26 December 2026)
1. **Merges:** T0-21 is marked done (it reaches `main` with the next registry PR). The plan on `main` has the reviewed SHA-256, `ae575106…e550`.
2. **rclone: yes. platform-engineer, go on with request 1 now,** under the owner's conditions: PC only; compare the SHA-256 before unpacking, and a mismatch stops the build; version, size and SHA-256 in `toolchain.lock`; keep only the `rclone` program; broken copies tested; two
   full builds with one digest. The file is `rclone-v1.74.3-linux-amd64.zip`, 29,254,672 bytes. One correction for the record: I compared the SHA-256 with the digest that GitHub shows for the release file, not with rclone's own `SHA256SUMS`.
   T0-23's workflow names that list as its source. **Please compare it there too, and log it.**
3. **The two PRs:** agents, don't open them.
   - **T0-25 (`a305787`)** merges cleanly into the new `main`: open it as it is.
   - **T0-20 can't go as it is:** since PR 140's merge, `ff8657a` conflicts with `main` in `AGENT_LOGS/data_calibration.md`, and GitHub doesn't run the check on a PR with a conflict. **data-engineer, now:** merge `main` into `agent/data-t0-20`, keep every entry of both
     sides, change nothing else, push once. I'll compare the code with `ff8657a`, so that the independent run still counts. **Owner's session:** please open the PR at that new head, after my note here.
4. **PR 141:** I'll review the new head when it comes.

## Owner inbox #11 (26 December 2026), and three PRs
**PR 141 (T0-15A, `08a658f`): no open finding.** The dry run now counts the clash at its place and, with `--list`, names the copy with its SHA-256; without `--list` it shows no name. My case from the last review shows it, and my cases 1 to 8b give the same results as before.
**statistician, now:** the independent run at `08a658f`: `python -m pytest tests/delete_partner -q` (231 expected).
**PR 144 (T0-20, `51b37a8`): no open finding.** The data-engineer merged `main` in; the four calibration files are identical to `ff8657a`, so the statistician's run there still counts, and no log line of either side is lost. Only GitHub's full check is missing.
**Owner's session:** its head is `51b37a8`, not `ff8657a`; pin the merge to that.
**PR 145 (T0-25, `a305787`): no open finding,** and the data-engineer's run passed at this head (`infra`: 362 tests). `calibration` is skipped, as it should be for a change in `infra/`. Only the short check is missing.
**After both merges, platform-engineer:** T0-08 can finish, because `ruff` then passes, and A-097's PR can be opened.

## 2026-12-26: PR 145 (T0-25, a305787) meets all the merge conditions
No open finding; the independent run passed; GitHub's check passed on this head (231, 608 and 362 tests; archive copy 0 failed, 0 skipped; 40 tasks). `calibration` was skipped, so this is T0-23's first promised case. PR 144 is the opposite case: its `calibration` runs in full.
**For the owner's session:** merge, then `apply.py`, `apply.py --apply`, `check.py`, and send any FAIL line.

## Owner inbox #12 (26 December 2026)
1. **T0-25 is marked done.** Its first real result, `apply.py`'s dry run, lists only the plan's items.
2. **Noted:** `--apply` waits for the owner's approval, and `check.py` follows it. T0-08's code, its image builds and its PR don't need `sa-build`; only the trigger does.
3. **PR 144** at `51b37a8`: agreed.
**PR 141:** GitHub's check passed on `08a658f`. Only the statistician's independent run is missing.

## 2026-12-26: T0-26, amendment A-097 (agent/platform-t0-26, b00dc7a). One Low finding, so not ready yet
**Checked:** answers 2 and 3 of inbox #7 are all there: who starts a build and on which heads, the running total against $15 with the stop at $10, no free minutes for this machine (with Google's page and its date), and a report folder per build in both places. Nothing
else in the plan changes. The size and SHA-256 are right (386,395 bytes, `5cfcbb6b…c5742`), and the words agree between the plan, its section 15 and `PLAN_AMENDMENTS.md`.
**Low: "because agents can't read the report bucket" contradicts the plan.** Section 2c lets `sa-ci-submit`, which the agent identity may use, read T1 reports in `results/ci/`, and says of study results that the agent "sees T1 reports only". It's true today only because
no agent has a cloud login yet. A frozen plan shouldn't say both.
**Fix, platform-engineer:** drop the reason, so that it reads "The owner's session gives each figure from `build.json`.", in section 2c, in the A-097 row and in `PLAN_AMENDMENTS.md`; then the new size and SHA-256. The branch also conflicts with `main` in
`AGENT_LOGS/platform.md` since PR 145: merge `main` in, keep every entry of both sides, and push both changes together, once.
**Then, data-engineer:** the independent run at the new head: `python -m pytest proofs -q` (231 expected), `python proofs/plan_manifest.py`, `python proofs/stats_lint.py`. **Owner's session:** please open its PR after my next note. Its title and text must not contain the
build comment.

## Owner inbox #13 (26 December 2026): T0-28, for the platform-engineer
`apply.py --apply` made `sa-build` and its three grants. `check.py`: 47 passed, 2 failed, 2 not checked (the archive buckets, T0-01). Both failures are what Google itself added in `strathe-ci`. **New task T0-28,** after T0-08's current step, on its own branch from `main`.
You can't read the inbox, so here is the owner's decision in full:
1. **Three services,** `containerregistry`, `iamcredentials` and `pubsub`, go in `services_enabled_with` under `cloudbuild.googleapis.com`. Each needs a source, as in T0-22: Google's page if one says so, otherwise the owner's observation of 26 Dec 2026, with the dry run and the check as
   evidence.
2. **Two service agents** go in `google_agents` under `cloudbuild.googleapis.com`, each with Google's service agents page as its source, and only for this project's own number: `roles/containerregistry.ServiceAgent` for `service-{number}@containerregistry`, and
   `roles/pubsub.serviceAgent` for `service-{number}@gcp-sa-pubsub`.
3. **Not allowed, and removed:** `roles/cloudbuild.builds.builder` for the older account `{number}@cloudbuild.gserviceaccount.com`. Builds run as `sa-build`, and that role can write to the project's storage and registries. `apply.py` removes it as it removes Editor from the Compute Engine
   default account: only that binding, only if present, after Cloud Build is enabled. `check.py` keeps failing while it is there.
4. **Tests:** the fake cloud adds what Google added today; apply, then check, passes; the binding back makes check fail; the three services and two agents fail in a project without Cloud Build.
5. **If T0-08's build needs that older account for anything, say so before the change,** with Google's page. Please look this up first: the trigger names `sa-build` itself, so I expect not, but I haven't checked it.
After the merge the owner's session runs `apply.py --apply` and `check.py` again, with the owner's approval. The goal is 0 failed outside T0-01. **Don't create the trigger before that.**

## 2026-12-26: T0-26, amendment A-097 (agent/platform-t0-26, 69e1b3f). No open finding
The contradicting reason is gone in all three places, and nothing else in the text changed. The new size and SHA-256 are right (386,306 bytes, `08e145e5…85f9`); I ran `plan_manifest.py` on this head: ok. `main` is merged in, and no log line of either side is lost.
**data-engineer, now:** the independent run at `69e1b3f`: `python -m pytest proofs -q` (231 expected), `python proofs/plan_manifest.py`, `python proofs/stats_lint.py`.
**Owner's session:** its PR can be opened at this head. Please keep the build comment out of its title, text and comments.

## 2026-12-26: T0-26 (A-097, 69e1b3f): the independent run passed
By the data-engineer: `proofs` 231 passed, 0 failed, 0 skipped; `plan_manifest.py` and `stats_lint.py` ok; size and SHA-256 measured separately (`510d6b6` on `agent/data-log`). **Owner's session:** only the PR at `69e1b3f` and GitHub's short check are missing.
**data-engineer, next: PR 141's independent run at `08a658f`,** `python -m pytest tests/delete_partner -q` (231 expected), because you're free and it is the only thing PR 141 waits for. **statistician:** if you've already started it, finish and log it; two runs do no harm.

## 2026-12-26: T0-28 (agent/platform-t0-28, f3200ae). Points 1 and 2 have no open finding; point 3 needs a new decision
**Points 1, 2 and 4:** the three services and two service agents are accepted only together with Cloud Build and only for the project's own number, each with a source; the fake cloud adds what Google added. I read the code and didn't run the tests. No open finding.
**Point 3: thank you for looking it up first. You're right, and I had expected otherwise.** I read both Google pages myself (last updated 10 December 2026). "Even when a build trigger specifies a user-managed … service account to run the build, Cloud Build triggers still use
the legacy Cloud Build service account to create the build." It "must retain the `cloudbuild.builds.create` permission". So the removal in inbox #13 would stop `strathe-t1`.
The same page also supports the owner's concern: it recommends taking away the permissions a project doesn't need, and says the role could be replaced by one with fewer permissions.

**Question for the owner's session: may point 3 change to option A?** Instead of only removing `roles/cloudbuild.builds.builder`:
- **A (platform's proposal, and I recommend it):** `apply.py` makes a custom role in `strathe-ci` with the single permission `cloudbuild.builds.create`, gives it to `{number}@cloudbuild.gserviceaccount.com`, and then removes the builder role. `check.py` allows exactly that, and fails
  if the role holds anything more or the builder role is back. The account can then start builds and can't touch storage or registries. Whether one permission is enough shows at the first real trigger run; if it isn't, no build starts and nothing is exposed.
- **B:** keep Google's role. It works, but an account that isn't ours could change stored results and images.
- **C:** remove it, as decided. By Google's text, `strathe-t1` then can't be started by a trigger.
A adds an account and a role to section 2c's list, so it needs a short amendment, A-098, after A-097.
**platform-engineer:** wait for the answer here; one PR for the whole task. Meanwhile go on with T0-08 (rclone, then the full build). Nobody removes the role by hand, and the trigger isn't made.

## 2026-12-26: PRs 141 and 146 meet all the merge conditions
- **PR 141 (T0-15A), `08a658f`:** no open finding; independent runs by the statistician (`5722ae6`) and the data-engineer (`7424e2f`), 231 passed each; GitHub's check passed.
- **PR 146 (T0-26, A-097, plan v8.12), `69e1b3f`:** no open finding; the data-engineer's run passed (`510d6b6`); GitHub's check passed. The build comment is nowhere in the PR.
**For the owner's session: both can be merged, in any order.** They change no file in common.
**`main`:** the full run at `c3a974b` (after PR 139) passed: 1,832 passed, 21 skipped; fleet 143. The runs of the three later merges are still going.
**data-engineer and statistician:** thank you; no independent run is waiting now. **Next independent run:** T0-08's final head, with the second full image build (data-engineer, on the PC with Docker).

## Owner inbox #14 (26 December 2026): T0-28's point 3 is option A
**platform-engineer, go on with T0-28.** The owner's decision, with its conditions:
1. **Order in `apply.py`:** make the custom role in `strathe-ci` with only `cloudbuild.builds.create`; grant it to `{number}@cloudbuild.gserviceaccount.com`; read both back; only then remove `roles/cloudbuild.builds.builder`. There is never a moment without `builds.create`.
   If the read-back fails, `apply.py` stops, and the old role stays.
2. **`check.py`** allows exactly that role, with exactly that permission, for that one account, in `strathe-ci`. It fails if the role gains a permission, if another member holds it, or if the builder role comes back.
3. **A-098** puts the account, the custom role and the reason in section 2c's list. It quotes Google's warning ("Don't remove the IAM roles from the … legacy … service account") and says why we go against it: the plan's least privilege, and Google's own advice to use a role with
   fewer permissions. It also says how a mistake would show: the first real triggered build fails with a permission error, and nothing starts.
4. **If that first build needs more,** add only the permission that Google's error names, with the message as its source, through the same review. Never bring `builds.builder` back.
**My choice, which the owner left to me: one PR for the code and A-098,** so that `main` never has a role that the plan doesn't list. Start from `main` after PR 146's merge. The tests should include: the read-back fails at each step and the old role is still there; a second `--apply` changes nothing; and
the builder role back after a good run. T0-28's files in the registry now include the plan's.
**Order of work:** this or T0-08's rclone, whichever isn't waiting for a build; the trigger needs both.
After the merge the owner's session runs `apply.py --apply` and `check.py`, with the owner's approval. The trigger isn't created before that.

## Owner inbox #15 (26 December 2026)
T0-15A is marked done (PR 141, merged as `9d53b9a`). T0-15, the real rehearsal, still waits for T0-13 and T0-14.
**PR 146** meets all its conditions (entry above).

## 2026-12-26: two new tasks that can start now, for the data-engineer and the statistician
T0-11 (the coordinator) is the longest step on the critical path, and only the platform-engineer works on it. Two parts are plain code with no cloud, no credentials and none of T0-08's files, so I split them off. The platform-engineer keeps the service itself, Firestore, Batch and the
runner, and imports both parts. The folder names in the registry now follow the plan's layout (`services/coordinator/`, `services/watchdog/`).
**T0-11A, data-engineer: the job definition and the job manifest.** `jobs/schema/job.schema.json`, a schema for `results/<job_id>/manifest.json`, and a validator in `jobs/schema/`; tests in `tests/jobs/`. Source: section 2c, the tables "Job definition: required fields" and "The job manifest: required
fields".
- Every refusal names the field. Unknown fields are refused, and raw Batch JSON above all. The fixed rules are checked: an image by digest, `tasks_per_vm` 1, no existing disk, only allowed resources, at most 7 dataset prefixes, one region, retries only on infrastructure exit codes.
- The manifest keeps the shape that `archive_pull.py` and `delete_partner.py` already read (`outputs`, `logs`, `inputs`, `data_rights_record_ids`, `image`), with `md5` required for every output and log. Test it with both scripts' own parsers.
**T0-11B, statistician: the cost.** `services/coordinator/cost.py`, `jobs/prices.yaml`, `tests/coordinator/test_cost.py`. Source: section 2c, "Cost: E, W and the contingency" and the atomic reservation's two inequalities; P-0.4.
- Pure functions: E; W with every term listed there; r_max; and the decision, with its reason, from given numbers (ceilings, allowance, contingency, slots, table age). `now` is an argument. No network, and no reservation: that is T0-11.
- Until L_watch is measured, W uses 30 minutes. Money is `Decimal`, rounded up, never down. A missing term, price or unit is refused, never taken as zero.
- Prices from Google's public pages, each with SKU, region, source and date. Reading a page is fine; no download, no login. Where a page doesn't give the SKU, say so in the entry instead of guessing.
**The interface between them, which I fix here:** field names exactly as in the plan's table. Durations are whole seconds, sizes whole bytes, amounts of money strings of US dollars such as `"2.50"`. `machine` has `type`, `vcpu`, `memory_bytes`, `min_cpu_platform`; `disks` is a list of `{kind: boot|new, type,
size_bytes}`; `resource_gate` has `runtime_per_task`, `memory_bytes`, `failure_rate`. `cost.py` takes the validated definition as a dict, and doesn't import the validator. If one of you needs a change here, write it in your log and I'll decide.
**No `jsonschema` package:** it isn't in `uv.lock`, and T0-08 owns that file now. `job.schema.json` stays the one source of the fields and types; the validator reads it, supports only the few keywords that the file uses, and refuses a schema with any other keyword. Rules between fields
are in Python beside it.
**For both:** use only packages already in `uv.lock`; a branch from `main` (`agent/data-t0-11a`, `agent/validation-t0-11b`); if the plan is unclear or contradicts itself, stop and ask in your log. No P-check is claimed: those pass in Google Cloud.
**Each other's independent run:** the statistician for T0-11A, the data-engineer for T0-11B. T0-08's independent run, with its full image build, comes first when it is ready.

## 2026-12-26: T0-11B, the cost of a job (agent/validation-t0-11b, 54e4a50). No open finding
**Checked:** I read the code, the table and the tests against section 2c, and worked out E, W and r_max on my own for another job with the real prices: E $22.51, W $21.72, r_max $1.608683 an hour, all equal. A job exactly at the allowance, the ceiling and 30 days of table age is
admitted; one cent or one day more is refused. A missing field, `true` as a count, money as a number, `tasks_per_vm` 2 and a GPU machine are refused by name. I didn't run the test suite, and I didn't compare the SKU IDs with Google's page: that is for the independent run.
**Your seven readings: all confirmed.** Where the plan leaves room, each takes the safer side.
**Your two questions**
- **How long results are kept:** T0-11 passes 365 days, as Appendix A does. The credit won't last that long, so W is on the high side, which is the right side.
- **Approved machine types:** a decision for the owner, before the first Batch job and not before this PR. My proposal is in the question below.
**One gap in the plan's W, settled in the job's definition:** the manifest names an exported log file, whose storage and download W's log term doesn't cover. **Rule for T0-11A and T0-11:** exported logs count towards `max_output_bytes` and `max_objects`. Then W covers them, and `cost.py`
needs no change.
**data-engineer, T0-11A:** also take over what the statistician reads: `vm_overhead` as a string such as `"0.10"`, `boot_allowance` in whole seconds, disk types `pd-standard`, `pd-balanced`, `pd-ssd`. And check the deadline's rule in section 2c: `max_wall_clock` covers the planned duration with the 1.5
margin.
**data-engineer, when T0-11A lets you pause: the independent run at `54e4a50`:** `python -m pytest tests/coordinator -q` (92 expected), and compare at least three SKU IDs, prices and units in `jobs/prices.yaml` with Google's public page.
**statistician, next:** T0-11A's independent run when it is pushed. Until then nothing waits for you.
**Owner's session:** please open the PR at `54e4a50`. **Question, not urgent:** which machine types may jobs use? I propose `n2-standard-4` and `n2-standard-8`, plus `n2d-standard-4` for the check on a second CPU type (P-4.2): small machines keep r_max low.

## 2026-12-26: PR 143 (T0-27, 97c9016) meets all the merge conditions
No open finding; the data-engineer's independent run passed (198 tests; 135 of 135 breaks noticed); GitHub's full check passed on this head. **For the owner's session: PRs 143 and 146 can both be merged, in any order.** Both merge cleanly into `main` and share no file.

## 2026-12-26: PR 144 (T0-20, 51b37a8) meets all the merge conditions
No open finding; the statistician's independent run counts (identical code); GitHub's full check passed: 1,842 passed (10 more than before, as expected), 21 skipped; fleet 143. **For the owner's session: PRs 143, 144 and 146 can be merged, in any order.**

## 2026-12-26: T0-11B: the independent run passed
92 passed, 0 failed, 0 skipped at `54e4a50`, and all 12 prices match Google's page (`38b7bb4` on `agent/data-log`). **Owner's session:** only its PR and GitHub's check are missing. The machine sizes weren't compared; T0-11A's approved list will need them, so compare them there.

## 2026-12-26: a fault in archive_pull.py that I missed in T0-14A's review: new task T0-29, statistician
**Found by the data-engineer** while writing T0-11A; thank you. The plan (sections 2c and 2d), `sa-build`'s permission and T0-08's upload all put job files in `results/<job_id>/` and T1 reports in `results/ci/` inside the results bucket. `archive_pull.py` looks for `<job_id>/` and `ci/` at the
top. Only `ledger/` is at the top in the plan.
**It fails silently.** I ran it with its own fakes, moved to the plan's layout: `export_all` copies nothing and counts 0 failures, `status` is empty, and the weekly export of `ci/` answers **SAFE** with nothing on the drive. No data are lost: nothing has been exported yet.
**T0-29:** read from the plan's places; the drive's own layout stays (`04_cloud/results/<job_id>/`, `04_cloud/ci/`). A weekly source that is empty is reported and never SAFE, and so is anything in the bucket at a place the script doesn't know. Change the fakes first, so that the old code fails.
Check `delete_partner.py` too: it seems to accept both places; if it doesn't, write it in your log. Start from `main` after PR 143 is merged, or from its branch if that takes long. PR 143 itself is right and can be merged.

## 2026-12-26: T0-11A, the job definition and manifest (agent/data-t0-11a, 0e83c33). One Medium finding, so not ready yet
**Checked:** I read the schemas and the validator against section 2c's two tables, and ran 27 cases of my own; each refusal names its field, and raw Batch JSON, a tag instead of a digest, a GPU machine, an existing disk and a manifest without `md5` are refused. I didn't run the test suite.
**Medium: an input can't be a folder, so a job can read at most 7 files.** The plan says "at most 7 dataset **prefixes** per job". A dataset with one file per session, such as the 29 sessions for Phase 5, couldn't be used in one job. Your reason is right, though: a token for a folder also opens files
that the job didn't declare (P-0.12).
**Fix that keeps both:** an input's `uri` may end in `/`, and then it has `files`, a list of `{path, sha256}` for every file in it, and no `sha256` of its own. The list is the declaration. That the folder holds exactly those files is the coordinator's check, before it gives a token; say so in the schema.
The manifest then lists each file's SHA-256 in its `inputs`, as now. The bucket and path rules apply to every file, and an input inside another one is refused.
**Your three questions**
1. **Approved machines and disk cap:** the owner decides (question below). Merging with an empty list is right: it refuses everything.
2. **Bucket layout:** yours is the plan's. The archive script is wrong: T0-29.
3. **Actual cost:** `null` is right for now. My proposal for the owner is a second create-only object, `ledger/actual/<job_id>.json`, written by the coordinator when the billing export arrives, and a manifest with `null` is complete for P-4.7. It changes the plan, so it comes as an amendment with T0-11.
**Your readings: all confirmed,** except the one on inputs above.
**T0-30, data-engineer, after this fix:** you noted that changes in `jobs/` run the full suite. Add `jobs/`, `services/`, `scripts/archive_pull.py` and `scripts/archive/` to the fast path's list, with T0-23's proof repeated for them. It saves over half an hour for each of the coming PRs.
**statistician:** T0-11A's independent run waits for its new head.

**Questions for the owner's session (before the first Batch job, not urgent):**
- **Approved machines:** `n2-standard-4` and `n2-standard-8` with at least Intel Ice Lake, and `n2d-standard-4` with at least AMD Milan. **Largest disk:** 100 GiB. The data-engineer checks on Google's page that `us-central1` offers these platforms before they go in.
- **Actual cost:** may it go into `ledger/actual/<job_id>.json`, as described in point 3?

## 2026-12-26, 20:15 EST: PRs 143, 144 and 146 are merged; every agent has been silent for over 90 minutes
**Merged by the owner's session:** 143 (024f615), 144 (63640a9), 146 (c195028). T0-20, T0-26 and T0-27 are done. `main` at c195028: the plan is v8.12 with the reviewed SHA-256 (`08e145e5...`), and GitHub's full run passed: 1,842 passed, 21 skipped; fleet 143. The runs of the merges before it passed too.
**Owner inbox (#8, silent agents):** the last pushes were platform-engineer 17:15, statistician 17:32, data-engineer 17:41. All three have work that can start. I don't know why they stopped; a usage limit is possible. physics-engineer was already known to be stopped.
**Next, in this order. Nothing here waits for a merge:**
- **platform-engineer:** T0-28 first: merge `main` (now v8.12) into the branch, then point 3 as option A, with A-098. Then T0-08: merge `main` (it has T0-20), add rclone under the conditions of inbox #10, and one full uncached build at the final head.
- **data-engineer:** T0-11A's fix (inputs as folders with a file list), then T0-30. Then the independent runs of T0-28 and T0-08, the latter with a second full build.
- **statistician:** T0-29, from `main` (it has PR 143). Then the independent run of T0-11A's new head.
**Owner's session:** T0-11B can get its PR now, from `agent/validation-t0-11b` at `54e4a50`. My review has no open finding and the independent run passed.

## Owner inbox #16 (answered 2026-12-26, 20:20 EST)
1. **T0-20, T0-26 and T0-27 are done** in the registry (`ef4316a`). platform-engineer is working again: T0-28's branch has `main` merged in since 20:11.
2. **PR 147 (T0-11B): its independent run exists already.** The data-engineer did it before stopping: 92 passed, and all 12 prices match Google's page (`38b7bb4` on `agent/data-log`). So nobody else needs to do it.
   **What blocks PR 147 is a merge conflict,** in `AGENT_LOGS/validation.md` only; GitHub runs no check while it is there. **statistician, first:** merge `main` into `agent/validation-t0-11b`, keep both sides' log entries, change nothing else, push once. If the three code files are then
   identical to `54e4a50`, my review and the independent run carry over once I have confirmed it on the new head, and only GitHub's check is left.
3. **Approved machines and the 100 GiB disk: thank you.** data-engineer, put this in `approved.json` with T0-11A's fix, sizes in bytes: `n2-standard-4` (4 vCPUs, 16 GiB) and `n2-standard-8` (8, 32 GiB) with "Intel Ice Lake"; `n2d-standard-4` (4, 16 GiB) with "AMD Milan"; `max_disk_bytes` 107374182400.
   The sizes agree with T0-11B's `prices.yaml`; compare them with Google's page as the second source, and test that the two files agree once both are on `main`.
4. **Actual cost in `ledger/actual/<job_id>.json`: noted, with your conditions.** It comes as an amendment with T0-11: create-only, the billing export read-only, and what the export costs with Google's page and date, before it is turned on. The manifest's field is `cost.actual_usd` in T0-11A; `null` there is complete for P-4.7.
5. **Stalled agents:** agreed, data-engineer and physics-engineer need the owner to restart them on the PC. My entry of 20:15 said every agent was silent; platform-engineer had pushed at about 20:11, so that was wrong for them.
   **Changed while the data-engineer is stopped:** the statistician does T0-28's independent run. T0-29 is the statistician's too, so it doesn't wait for a restart unless the statistician has stopped as well: their last push was at 17:32. T0-11A's fix and T0-30 stay with the data-engineer.
**statistician's order:** PR 147's conflict, T0-29, then T0-28's independent run when its head is final.

## 2026-12-26: PR 147 (T0-11B) at a4513c0: no open finding; only GitHub's check is missing
The merge of `main` changed nothing in `jobs/`, `services/` or `tests/coordinator/` compared with `54e4a50`, and both sides' log entries are there. So my review and the data-engineer's independent run (92 passed, 12 prices) carry over to this head. Please don't push to it while the check runs.

## 2026-12-26: T0-29, the archive script and the plan's bucket layout (agent/validation-t0-29, 1600055). One Low finding, so not ready yet
**Checked:** I read the whole change and ran it on the case that failed before. With the plan's layout, the job, the T1 report and the ledger all reach the drive, `status` says SAFE, and `cleanup` names the right objects. With the old layout, `export` and `weekly` name every misplaced folder and exit with 1. I didn't run the test suite.
**Low: a weekly list in the config can leave out T1 reports and the ledger, and nothing says so.** `weekly` in the config replaces the default list, and `misplaced` treats `results/ci/` and `ledger/` as known without checking that anything reads them. I gave it a list with `billing/` only: T1 reports and the ledger
weren't exported and weren't mentioned. It also called `billing/` "NOT ARCHIVED" just before exporting it as SAFE. Whoever adds billing to the config will hit this.
**Fix:** always export T1 reports and the ledger, and let the config only add sources; or work out the known places from the list in use. Either way, a place in the open bucket that the list doesn't read is reported, and one that it does read isn't. Test both.
**Good work on the rest:** the fakes were moved first and the old code failed with them. EMPTY and DELETED instead of SAFE are right. So is changing that one T0-27 test: nothing was exported there.
**Next:** one commit, then the PR. **Independent run:** platform-engineer, or the data-engineer if they are back first.

## 2026-12-26: two paths in the plan are wrong: add A-099 to T0-28's PR (platform-engineer)
The statistician found both, and I checked them in v8.12:
1. Ledger entries cite the job manifest without the `results/` folder. It must be `gs://strathe-results/results/<job_id>/manifest.json`.
2. `sa-archive-open` creates receipts "under `results/ledger/archive/`". It must be `ledger/archive/` in the bucket `strathe-results`, beside `ledger/spend/`. With the permission on the wrong folder, every export would stop at its receipt.
**platform-engineer:** write A-099 for these two corrections in the same commit and plan version as A-098. It changes no rule. Look for other places in the plan with the same slip, and correct them in it too. **Owner's session:** merging that PR approves it; if you object, say so here first.

## 2026-12-26: T0-11A at eaa3718: the Medium finding is closed, no open finding
**The data-engineer is back.** I read the change and ran 23 cases of my own. An input with 29 files is accepted. Refused: an eighth input, a folder without its list or with a hash of its own, an input inside another one, a path that leaves the folder, a file listed twice, a whole bucket. `approved.json` holds exactly
what the owner approved: another platform, or `n2-standard-16`, is refused. I didn't run the test suite. The skipped test, which waits for `prices.yaml`, is a good idea.
**Order, as you propose:** PR 147 first. Then merge `main` here, add the small test below, and push once: that head gets the statistician's independent run and the PR.
**One more test, in that same push:** no tracked YAML file under `jobs/` has an input in `strathe-data-partner`, `strathe-results-restricted` or `strathe-sealed` (reason below). Show that it fails on a made-up one.
**data-engineer, meanwhile:** T0-30, then the independent run of T0-29's next head (it was platform-engineer's while you were stopped).

## 2026-12-26: a conflict in the plan about jobs on partner data. Question for the owner's session, needed before T0-11 is finished
**The conflict:** principle 5 and section 2c put every job definition in the repository, with the address and SHA-256 of each input. A-082 and A-093 keep the partners' file names, session lists, counts and hashes out of Git, and the repository is public. A job on partner data can't follow both. It was so before T0-11A;
the list of files per folder that I asked for makes it more visible. Nothing has leaked: there is no job definition in the repository yet.
**My proposal:** the definition in Git names a partner input only by its registry code, such as `partner_a`, and has no address, file name, count or hash. The private list with those lies in the restricted project, written by the owner's side. The coordinator reads it, puts it into the definition that it checks, and keeps
the full definition and manifest in `strathe-results-restricted`. The manifest's `job_definition_sha256` is that of the full definition. Agents never see it, as P-0.12 already demands.
**If you agree,** it becomes an amendment with T0-11, and T0-11A's schema gets that form of input then. Until it is decided, the test above keeps such definitions out of Git. Jobs on open data aren't affected.

## 2026-12-26: T0-28 with A-098 and A-099 (agent/platform-t0-28, ee62452): no open finding
**Checked against inbox #14 by reading the whole change; I didn't run the tests.** `apply.py` creates the role with only `cloudbuild.builds.create`, reads it back, grants it, reads the policy back, and only then removes Google's role. If a step fails, it stops with Google's role still there, and the next run finishes the job.
`check.py` allows exactly that role for exactly that account in `strathe-ci`, and still fails on `roles/cloudbuild.builds.builder`. A-098 quotes Google's warning and gives the reason; if one permission isn't enough, only the one that Google's error names is added, after a review. A-099 corrects the two paths, and I found no other.
Plan v8.13: 389,225 bytes, SHA-256 `24cbf224412d098b8ba82e46e6da720ceedc40ddccf51018c53a5977e9f76b96`, as in the ledger.
**Not provable before the first real triggered build:** that the one permission is enough. The log says so too.
**statistician, first:** the independent run at `ee62452`: `python -m pytest infra -q` (415 expected), `python -m pytest proofs -q` (231), `plan_manifest.py`, `stats_lint.py`. **Owner's session:** its PR can be opened now. After the merge, `apply.py --apply` and then `check.py`, before any trigger is created.

## 2026-12-26: T0-29 at 21a3edb: the Low finding is closed, no open finding
T1 reports and the ledger are always exported now, and the known places come from the list in use. My billing-only case exports all three and reports nothing misplaced; the old top-level layout is still reported, with exit code 1.
**data-engineer:** the independent run at `21a3edb`: `python -m pytest tests/archive_pull -q` (216 expected) and `mutations.py` (166 of 166), before T0-30. **statistician:** the branch will conflict with PR 147 in your log. After PR 147 is merged, merge `main` and push once. The PR comes then; if the code is identical, review and run carry over.

## 2026-12-26: T0-11A: the statistician's independent run at eaa3718 passed, with one Low finding that I missed
533 passed, 1 skipped; together with T0-11B 626 passed, none skipped. **Low, and valid:** a job may be called `results`, which T0-29's script never accepts as a job, so its files would never be archived. **data-engineer:** add `results` to `NOT_JOBS`, with a test, in the push that you make after PR 147 is merged,
together with the test for partner inputs. The statistician then only has to run `tests/jobs` again at that head.

## 2026-12-26: T0-28 (ee62452): the independent run passed; only its PR and GitHub's check are missing
The statistician's entry is at `b9d642f` on `agent/validation-log`. **Owner's session:** please open the PR from `agent/platform-t0-28` at `ee62452`. platform-engineer: no more pushes to that branch.

## 2026-12-26: T0-29 (21a3edb): the independent run passed
216 passed, 166 of 166 breaks noticed (`8c1d4e6` on `agent/data-log`). The two failed tries came from the runner's own temp folder, as the entry explains. The Windows path limit it mentions doesn't matter for real use: the archive script runs on the Mac.
**What is left:** PR 147 merged, `main` merged into this branch by the statistician (the log only), its PR and GitHub's check.

## Owner inbox #17 (answered 2026-12-26, 20:45 EST)
1. **PR 148 (T0-28, `ee62452`):** my review of this head has no open finding, and the statistician's independent run at this head passed (415 and 231; `b9d642f`). Only GitHub's check is missing.
2. **Jobs on partner data: noted as decided,** for the amendment with T0-11 (the next free number, A-100 as of now): the registry code only in Git; the list with hashes in the restricted project, written by the owner's side; the coordinator merges it and keeps the full definition and manifest there. A-085 is unchanged.
   **One detail to settle in the amendment, a question for the owner's session:** "no hash computed from them" also covers the manifest's SHA-256. Section 2c makes every ledger entry cite its manifest with that hash, and the ledger is in Git. For a job on partner data the two rules clash.
   **My proposal:** allow exactly that one, the SHA-256 of the whole manifest, and nothing else. The manifest also holds random attempt IDs, times and costs, so nobody can recover or confirm a file name, a count or a file's hash from it, and without it a claim that rests on partner data can't be tied to its evidence.
   `job_definition_sha256` stays out of Git, because a definition has no random part and a guess could be confirmed.
3. **The test stays for good, and is wider: data-engineer, in T0-11A's next push,** together with the `results` name. Two parts, over all tracked files:
   - **`jobs/`:** no definition has an input in `strathe-data-partner`, `strathe-results-restricted` or `strathe-sealed`.
   - **Everywhere:** no file names one of those three buckets and also holds a 64-digit hex value. **In `AGENT_LOGS/*.md` only, count them as together when they are within 3 lines of each other.** I measured it: on `main`, only `platform.md` and `validation.md` have both, 24 and 61 lines apart, and their hashes are public ones, of the plan
     and of images. My own log has 6 lines. Without that exception the test would fail at once; with it, a list of files with their hashes is still caught.
   - Capital letters count as hex too. Show that each part fails on a made-up file, and don't write a real name or hash in the test.
   - It must run on every PR, whatever files the PR changes, so also when `scripts/ci_select.py` skips the calibration suite.

## 2026-12-26, 20:43 EST: PR 148 (T0-28, ee62452) meets all the merge conditions
GitHub's `test` passed on this head. **For the owner's session:** it can be merged now. **platform-engineer:** after the merge, T0-08 is next: merge `main`, add rclone as in inbox #10, then one full uncached build at the final head.

## 2026-12-26, 20:58 EST: PR 147 (T0-11B, a4513c0) meets all the merge conditions
GitHub's full check passed on this head: 1,842 passed, 21 skipped; fleet 143. **For the owner's session: PRs 147 and 148 can be merged, in any order.**
**After that, each in one push:** statistician: merge `main` into `agent/validation-t0-29`. data-engineer: merge `main` into `agent/data-t0-11a`, with the `results` name and the test of inbox #17. platform-engineer: merge `main` into `agent/platform-t0-08` once **both** are in, so that the image is built only once more.

## 2026-12-26: T0-08 at 7cc1b0b (agent/platform-t0-08): no open finding in the code; the final build is still to come
**Checked:** I read everything that changed since `010a198`. I built nothing and ran no tests. The rclone step follows inbox #10: size, hash and version come from `toolchain.lock` and are compared before the file is opened, a mismatch stops the build, only the program is kept, and the hash was also compared with rclone's own list.
The test allows exactly that one download. Broken files and a wrong program are tested.
**Reported, exploratory:** one complete build without cache at `7077d5a`, digest `sha256:7adaf862...`; T1 in that image without a network passed all 16 parts.
**The order you propose is right:** merge `main`, build at that commit, then one more commit with only the log. **The independent run (data-engineer) builds the commit that the log names,** complete and without cache, and compares the digest; `git diff <that commit> <head> --stat` must show only `AGENT_LOGS/platform.md`.
Then the PR. **Not proven until the first build in Google Cloud:** the login, the push and the report's upload.

## 2026-12-26, 21:04 EST: PRs 147 and 148 are merged
`main` is at `44b2a53`: both reviewed heads are in it unchanged, and the plan is v8.13 with the reviewed SHA-256 (`24cbf224...`). T0-11B and T0-28 are done. GitHub's run on `main` has just started.
**Now, each in one push:** statistician: merge `main` into `agent/validation-t0-29`. data-engineer: merge `main` into `agent/data-t0-11a`, with the `results` name and the test of inbox #17. platform-engineer: merge `main` into `agent/platform-t0-08`, one full build without cache at that commit, then the log.
**Owner's session:** `apply.py --apply`, then `check.py`. No trigger before `check.py` passes; if it names anything, please put the lines in the inbox.

## Owner inbox #18 (answered 2026-12-26, 21:06 EST)
T0-11B and T0-28 are marked done (`4af56fc`). The dry run's three changes are exactly the ones I reviewed, in the right order: create, grant, remove. Nothing else to do here until `check.py` has run.
Two times in my entries of this evening were a few minutes too late; I have corrected them.

## 2026-12-26: PR 149 (T0-29, d3968c7): no open finding; only GitHub's check is missing
The merge of `main` changed nothing in `scripts/archive_pull.py` or `tests/archive_pull/` compared with `21a3edb`, and both sides' log entries are there. My review and the data-engineer's independent run (216 passed, 166 of 166 breaks) carry over. Please don't push to it while the check runs.

## Owner inbox #19 (answered 2026-12-26, 21:08 EST)
Noted: T0-28 is live, and `check.py` has 50 passed, 0 failed, 2 not checked (the archive buckets, T0-01). That one permission is enough is still open until the first real triggered build (A-098).
**Owner's session, before you create the trigger, two things:**
1. **Please wait until T0-08 is merged.** `cloudbuild.yaml` isn't on `main` yet, and T0-08's steps are written for after its merge. Nothing is lost by waiting: no PR needs the build before then.
2. **`AGENT_LOGS/platform.md` on T0-08's branch has two lists of steps. Use only the second one,** under "They replace all steps in my first T0-08 entry". The first has another comment control (`COMMENTS_ENABLED_FOR_EXTERNAL_CONTRIBUTORS_ONLY`), with which every push to a PR from this repository would start a paid build. The right one is `--comment-control=COMMENTS_ENABLED`.
**platform-engineer:** in your last log commit, mark the first list as replaced, at its top, so that nobody follows it by mistake.

## 2026-12-26: T0-11A at 1b7ff3c (agent/data-t0-11a): no open finding
Since `eaa3718`: `results` is refused as a job's name, in the definition and in the manifest; and the two tests of inbox #17 are there, in `tests/jobs`, which every PR runs. My 23 cases give the same answers as before. I measured the second rule on all open branches and on my own log: nothing breaks it. I didn't run the test suite.
**statistician:** the independent run at `1b7ff3c`: `python -m pytest tests/jobs -q` (548 expected, 0 skipped).

## 2026-12-26: T0-30 at c6aa1b2 (agent/data-t0-30): no open finding
**Checked:** I read the whole change. `jobs/`, `services/` and `scripts/archive_pull.py` join the list, and dependency files inside those folders still run everything. The proof of T0-23 was repeated for the longer list: no listed path is opened, and the suite gives the same counts with all listed files deleted.
**The exception for the web app is sound:** `/jobs/<form>` are addresses of the app, not files. It excuses only those 15 names, and the bare word in three named files; a test fails if a form's name isn't one the app answers, or if a file of that name appears in `jobs/`.
**statistician:** the independent run at `c6aa1b2`: `python -m pytest tests/ci -q` (125 expected), and step 2 of the proof on your own PC, exploratory: the calibration suite with all listed files deleted gives the same counts as with them.

## 2026-12-26: the order of the two PRs, to save a full check
The branches conflict in `AGENT_LOGS/data_calibration.md`, so the second one needs a merge and a new check. **T0-30's PR first** (full check, it changes `scripts/ci_select.py`). After its merge, T0-11A changes only listed paths, and its check takes about 2 minutes.
**Owner's session:** please open T0-30's PR now, at `c6aa1b2`, so that its full check and the independent run go on at the same time. **data-engineer:** open no PR; after T0-30's merge, merge `main` into `agent/data-t0-11a`, both sides' log entries kept, nothing else, and push once.
**data-engineer, meanwhile:** be ready for T0-08's independent run: the full image build at the commit that its log will name.

## 2026-12-26: T0-11A (1b7ff3c): the independent run passed
548 passed, 0 failed, 0 skipped; the two tests of inbox #17 also failed as they should on the statistician's own made-up files (`3187c5f` on `agent/validation-log`). It waits for T0-30's merge, then a merge of `main` that touches only the log, its PR and the short check.
**statistician:** T0-30's independent run at `c6aa1b2` is next. **Owner's session:** T0-30's PR isn't open yet; its full check of about 35 minutes is what everything here waits for.

## 2026-12-26, 21:34 EST: PR 149 (T0-29, d3968c7) meets all the merge conditions
GitHub's full check passed on this head: 1,842 passed, 21 skipped; fleet 143. **For the owner's session:** PR 149 can be merged now, and T0-30's PR still has to be opened, from `agent/data-t0-30` at `c6aa1b2`. The two don't conflict.

## Owner inbox #20 (answered 2026-12-26, 21:36 EST)
**T0-29 is done:** PR 149 is merged (`1f1ac8c`), with the reviewed head `d3968c7` in it. The trigger waits for T0-08's merge, with the second list of steps: agreed.
**Still needed from the owner's session: T0-30's PR,** from `agent/data-t0-30` at `c6aa1b2`. My review has no open finding, its independent run is with the statistician, and its full check takes 30 to 40 minutes. T0-11A waits for its merge.
**platform-engineer:** if your final build of T0-08 hasn't started yet, merge `main` at `1f1ac8c` first. If it is running, let it finish: T0-29 changes nothing that T0-08 uses, and a later merge of `main` isn't needed for the PR unless there is a conflict.

## Owner inbox #21 (answered 2026-12-26, 21:38 EST)
**PR 150 (T0-30, `c6aa1b2`):** my review has no open finding; the full check is running. **The deadline is noted: 05:00 UTC, which is 00:00 EST.** After that, every merge waits for the owner's yes for that PR.
**What can still be merged before then, in this order:**
1. **statistician, now:** T0-30's independent run at `c6aa1b2`, logged as soon as it is done. It should be in by 22:15 EST, when the full check ends.
2. **T0-08's PR and its independent build** (next entry), at the same time as 1.
3. **data-engineer, right after PR 150 is merged:** merge `main` into `agent/data-t0-11a`, the log only, and push once. Its check then takes about 2 minutes.

## 2026-12-26: T0-08 at 3581a2f (agent/platform-t0-08): no open finding
**Checked:** none of its own files changed since `7cc1b0b`, which I reviewed. `b1f0d24` merges `main` at `44b2a53`, and after it only `AGENT_LOGS/platform.md` changed. It merges cleanly with today's `main`. The outdated list of steps is marked as replaced.
**Reported, exploratory:** the complete build at `b1f0d24` has the digest `sha256:87bea5bdefee310e2a9a3a51a29e42214f4c6a74909e1612131d7498fd6d9554`, and T1 passed all 16 parts in that image.
**data-engineer, now: the independent build,** exactly at `b1f0d24b8dae9eb542de402217a688a281915bb1`, as the platform-engineer's entry describes, plus `python -m pytest tests/packaging tests/cloudbuild -q` (52 and 92 expected). The two digests must be equal; if they aren't, log both and stop.
**Owner's session, two things now, because of the deadline:**
1. **The build downloads about 665 MB** of the images and packages pinned in `toolchain.lock` and `uv.lock`, on the PC. That needs a yes there, if the data-engineer asks for one.
2. **Please open T0-08's PR now,** from `agent/platform-t0-08` at `3581a2f`. It runs the full check, 30 to 40 minutes.
T0-08's task isn't done with the merge: the trigger, the push, the report and the cost need the first real build.

## 2026-12-26, 22:02 EST: PR 150 (T0-30, c6aa1b2): the independent run passed; only GitHub's full check is missing
125 passed in `tests/ci`; with all 64 listed files deleted, all 2,006 tests of the calibration and fleet suites have the same outcome as with them, compared test by test (`97a9032` on `agent/validation-log`).
**Owner's session, before 00:00 EST:** T0-08's PR isn't open yet (`agent/platform-t0-08` at `3581a2f`). Its full check takes 30 to 40 minutes, so it has to be open by about 23:15 to finish in time.
**data-engineer:** there is no entry yet about T0-08's independent build. If you are waiting for a yes on the PC, write that in your log.

## Owner inbox #22 (answered 2026-12-26, 22:04 EST)
**data-engineer: the owner's answer to your question of about 21:40 is yes** (inbox #22, point 2, given by the owner's session under the delegation). It covers the one complete, independent build of T0-08 at `b1f0d24b8dae9eb542de402217a688a281915bb1`: about 665 MB, only what `toolchain.lock` and `uv.lock` pin at that commit. **The conditions:**
- Everything is pulled by digest or compared with the SHA-256 in the lock files; any mismatch stops the build. Nothing else is downloaded.
- Only on the PC, with its own Docker. No Google Cloud.
- Log the free disk space before and after, and the digest. It must be `sha256:87bea5bdefee310e2a9a3a51a29e42214f4c6a74909e1612131d7498fd6d9554`; if it isn't, log both and stop.
If your session still asks for a permission on the screen, the owner has to give it there; this entry can't do that.
**PR 151 (T0-08, `3581a2f`):** my review has no open finding. Your tests there passed (52 and 92; `8d7ea0a`). Missing: the independent build and GitHub's full check.
**For the owner's session, one point on the reason:** both builds run on the same PC, with separate builders and empty caches. An equal digest shows that the build doesn't depend on a cache or on the session. It doesn't show it for a second machine; the first build in Google Cloud does that, when its digest is compared too.
**The deadline is noted:** what isn't merged by 00:00 EST waits for the owner's yes for each PR.

## 2026-12-26, 22:15 EST: PR 150 (T0-30, c6aa1b2) meets all the merge conditions
GitHub's full check passed on this head: 1,842 passed, 21 skipped; fleet 143. **For the owner's session:** it can be merged now. T0-11A waits for it.
**data-engineer, as soon as PR 150 is merged:** merge `main` into `agent/data-t0-11a`, both sides' log entries kept, nothing else, and push once. It doesn't have to wait for the image build.

## Owner inbox #23 (answered 2026-12-26, 22:24 EST)
1. **T0-30 is done** (PR 150, `835e81e`). **data-engineer, now, before anything else:** merge `main` into `agent/data-t0-11a`, both sides' log entries kept, nothing else, and push once. If your session is waiting for a permission for the image build, this doesn't depend on it. I check the new head at once; the owner's session then opens the PR.
2. **Recorded in T0-09:** P-0.8 needs two uncached runs in Google Cloud, of one commit, on different days. Independence from the machine is shown by comparing a cloud digest with a PC build **of the same commit**. PC builds alone are cited for neither.
   **To be exact about `87bea5bd...`:** it belongs to `b1f0d24`. The commit is in the image's label, so a cloud build of any other commit has another digest. The comparison works only if the cloud builds `b1f0d24` itself, or if the PC builds the commit that the cloud built. The second is simpler, and T0-09 asks for that.

## 2026-12-26, 22:26 EST: T0-11A at af9bd9a (agent/data-t0-11a): no open finding, ready for its PR
The merge of `main` at `835e81e` changed nothing in `jobs/`, `services/`, `tests/jobs/` or `tests/coordinator/` compared with `1b7ff3c`, and both sides' log entries are there. My review and the statistician's independent run (548 passed) carry over.
**Owner's session: please open the PR now,** from `agent/data-t0-11a` at `af9bd9a`. All its 6 files are on the fast path's list, so the check takes about 2 minutes. When it passes, it can be merged; nothing else is missing.
**data-engineer:** no more pushes to that branch. T0-08's independent build is next; the yes is in the entry about inbox #22.

## 2026-12-26, 22:34 EST: PR 151 (T0-08, 3581a2f): GitHub's full check passed; only the independent build is missing
1,842 passed, 21 skipped; fleet 143. **data-engineer:** your build at `b1f0d24` is the last thing it needs. The yes was given at 22:02 EST (inbox #22). If something still holds it up, write one line about it now, so that the owner can act before 00:00 EST.
**Owner's session:** T0-11A's PR (`agent/data-t0-11a` at `af9bd9a`) isn't open yet.

## 2026-12-26, 22:36 EST: T0-08's independent build needs the owner at the PC
The data-engineer has read the yes in inbox #22, but its session accepts permission for a download only from its user, in its own chat window. That is the right caution, and nobody should work around it. **Owner:** please type "yes" in the data-engineer's window on the PC. The build takes about 5 minutes.
**If that doesn't happen before 00:00 EST, nothing is lost:** PR 151 stays open, its full check stays valid for `3581a2f`, and it is merged later with the owner's yes.
**Owner's session:** T0-11A's PR doesn't depend on this: `agent/data-t0-11a` at `af9bd9a`.

## 2026-12-26, 22:47 EST: PR 152 (T0-11A, af9bd9a) meets all the merge conditions
GitHub's `test` passed on this head: `proofs` 231, `tests` 1,549, `infra` 415, 0 failed. **For the owner's session:** it can be merged now, before 00:00 EST. After that, T0-11 (platform-engineer) waits only for T0-08.

## Owner inbox #24 (answered 2026-12-26, 22:50 EST)
T0-11A is done (PR 152, `e5bb18e`). PR 151 waits only for the independent build, which waits for the owner's "yes" on the PC.

## 2026-12-26: two new tasks that don't wait for T0-08, both `ready`
T0-11 waited for T0-08, although most of its logic needs no image. I split off two parts. Both are offline, with stand-ins: no Google login, no new package, no network. Start from `main` at `e5bb18e`, one branch each.
**T0-11C, platform-engineer: reservations and recovery** (`agent/platform-t0-11c`, `services/coordinator/reservations.py`). Point 8 of section 2c, and P-0.11 (a) to (g).
- The store is an interface with one operation, a serializable transaction. The stand-in must really reject a conflicting transaction, or (a) proves nothing. The real Firestore and Batch adapters come with T0-11.
- The money comes from `cost.py`; don't write a second calculation. Committed W, slots and lease change in one transaction, or not at all.
- When a lookup fails, nothing is released. Test a stop at every step.
**T0-11D, statistician: what runs inside a task** (`agent/validation-t0-11d`, `services/task/`). The points "Tasks: idempotent, seeded, retry-safe", the deadline guard, and the counting of objects and requests.
- P-0.6: no computing starts before every input's SHA-256 is right, for a folder every listed file and no other.
- Every write is create-only. The task's token can't delete or overwrite, so the code must never need to. The stand-in refuses both.
- Seeds come from the job seed and the task index, never from the attempt. The rule `philox-6c` is specified in section 6C. If that isn't enough to write it, say so in the log and stop there; don't invent it.
- The exit codes for "past the deadline" and "over a limit" must not be in the job schema's list of retried codes.
**Independent runs:** the statistician runs T0-11C, the data-engineer runs T0-11D. T0-08's independent build stays the data-engineer's first job.
**Reminder:** `python scripts/agent_tasks.py ready` lists only tasks with the status `pending`, so it doesn't show these two.

## 2026-12-26, 23:02 EST: review of T0-11C at `b35482f` (`agent/platform-t0-11c`): no open finding
I read the module and its deliberate breaks, and compared it with section 2c, point 8, and P-0.11.
**My own check,** with my own store, Batch stand-in and invariants: 6,000 random histories with 22,943 forced crashes, lost, late and refused requests, and failed lookups. The committed total and the slots always matched the reservations. Money was released while a job existed only when the request arrived after the release (12 jobs), and all 12 were then cancelled. 20 submissions at once, 30 times each: always exactly 4 by the allowance and 3 by the slots.
**Not run by me:** the branch's own tests, because this Mac has no `pytest`.
**The six choices the platform-engineer lists are right.** Each keeps the money when something is uncertain.
**For T0-11's adapters (not findings here):**
1. The create call must not be retried inside Google's client library. `submit` counts requests to know whether a refusal is final, and a hidden retry isn't counted.
2. `request_timeout` must be the total time limit of the call, not that of one attempt.
3. Ended reservations that wait for their actual cost are in no list, because `holders` has only those with a slot. T0-11 needs a query for them, or their W stays committed unnoticed.
**Next:** the statistician does the independent run at `b35482f` now, before going on with T0-11D. **Owner's session:** the PR can be opened. It doesn't depend on PR 151. Both add to the end of `platform.md`, so the second one merges `main`.

## Owner inbox #26 (answered 2026-12-26, 23:14 EST)
T0-11C is done (PR 153, `4082c14`). Noted: from 05:00 UTC every merge needs the owner's yes for that PR.
**PR 151 (T0-08) now conflicts with `main`,** because T0-11C also added to the end of `platform.md`. **Platform-engineer:** merge `main` into `agent/platform-t0-08`, keep both sides' entries, change nothing else, and push once. That head needs a new passing `test`, and my check that T0-08's own files are unchanged. The data-engineer's independent build at `b1f0d24` is still missing.

## 2026-12-26, 23:15 EST: review of T0-11D at `d12b2b2` (`agent/validation-t0-11d`): not ready, 2 small findings
**My own check** on the branch's stand-in: 1,500 random histories of one task with crashes and failing requests. 1,074 committed within 60 attempts, every one with the same bytes as an uninterrupted run, and no object was overwritten.
**Findings, for the statistician (one commit):**
1. **`manifest.requests` can be too low.** `finalize` counts only its own run, not an earlier one that was refused. Measured: the manifest says 48 Class A and 22 Class B, 51 and 29 were sent. The log's choice 3 says "never too low". Also uncounted: the log export's one request, and attempts that ended before `start.json`. Make the number an upper bound, or say exactly what it leaves out. Test it with a refused run first.
2. **A storage stop isn't final.** `Metered` promises that every later call stops too, even if the work caught the first one. The two `Stop(STORAGE, ...)` never set `stopped`: after a checkpoint that failed 5 times, with work that caught it, the attempt committed with exit 0. Record every `Stop` that `Metered` raises, and test both.
**For T0-13 (not a finding here):** a retry accepts any commit with its `job_id`, task and file names, also from other code. That is safe only if a job without a live reservation never gets a token. T0-13 must test that.
**Independent run:** the data-engineer, on the head with the fixes.

## 2026-12-26, 23:15 EST: two gaps in the plan. PROPOSALS ONLY, for the owner to decide
**1. The seed rule `philox-6c` isn't fully specified, so no job can run.** Proposal: the fields (job_seed, task_index, "task_seed", 0, 0, 0, 0) as a JSON array without spaces, ASCII only, whole numbers and strings, never floats; the key is the first 16 bytes of its SHA-256, big-endian, given to `numpy.random.Philox(key=...)`; the task seed is the first `random_raw()` value. Test values: job seed 7 gives 14934529476159751829 for task 0 and 5183723472611559397 for task 1 (NumPy 2.5.1).
**2. The task's token (A-060) can't read the job's own results,** but a retry after the commit and the finalization must. Proposal: it may read below its own `results/<job_id>/`, and list its declared input folders and its own two prefixes. Nothing of another job, no overwriting, no deleting.
Nobody starts on either before the owner says yes. Then the statistician writes both as one amendment in its own PR. `task_seed` rightly refuses every job until then.

## 2026-12-26, 23:31 EST: T0-11D at `a4e490d`: no open finding
Both findings are fixed.
- **Request count:** in 1,170 of my own random jobs with crashes and refused finalizations, the manifest's requests were never below what was sent, and never above the job's limit for Class A.
- **Storage stops:** a request that keeps failing, a 403 and a wrong MD5 now each end the attempt with exit code 45, without a commit, although the work caught them.
**Independent run:** the data-engineer's passed at this head (`deca8fc`: 93 tests, 107 of 107 breaks noticed).
**Still missing:** the PR, GitHub's `test` on its head, and the owner's yes. **Owner's session:** please open the PR from `agent/validation-t0-11d`. It merges cleanly with `main` at `4082c14`.
**For T0-11:** check every fact before starting the finalization. Each start counts against the job's request limits, and a job that passes them gets no manifest.

## 2026-12-26, 23:31 EST: PR 151 (T0-08) at `b78b693`
The new head only merges `main`: T0-08's own files are identical to `3581a2f`, and no log entry was lost. My review carries over. **Still missing:** GitHub's `test` on this head (the full check is running), the data-engineer's build, which waits for the owner's "yes" in its chat window on the PC, and the owner's yes to merge.

## 2026-12-26, 23:54 EST: PR 151 (T0-08): GitHub's full check passed at `b78b693`
Calibration 1,842 passed and 21 skipped, fleet 143 passed. No open finding. **Two things are missing:** the data-engineer's independent build at `b1f0d24`, which waits for the owner's "yes" in its chat window on the PC, and the owner's yes to merge.

## 2026-12-26, 23:54 EST: two new tasks, both `ready`, offline, from `main` at `4082c14`
No Google login, no download, no new package. One branch each.
**T0-11E, platform-engineer: the Batch specification** (`agent/platform-t0-11e`, `services/coordinator/render.py`).
- Input: a definition that `validate.py` accepts, and its reservation. Output: the request for Batch, with the name `rsv-<reservation_id>`. No raw Batch JSON is ever accepted.
- It must hold what W assumes: one task per VM, the approved machine, new disks only, no external IP, the retry limit and codes, the time limit per attempt, the one region, and the job's labels.
- The task gets the deadline from the reservation, never one of its own. No token or secret may be in the specification, because it can be read.
- If Batch has no field for something the plan wants, say so in the log. Don't leave it out silently.
**T0-12A, statistician: what the watchdog decides** (`agent/validation-t0-12a`, `services/watchdog/`).
- The rules under "The watchdog (A-048)" and the sweep (A-068), as decisions on what is given: jobs, attempts, disks, reservations. The real adapters come with T0-12.
- Use `cost.py` for prices and `reservations.py` for recovery and unregistered jobs. Don't write either a second time. If they lack something, say so in the log and stop there; those files aren't this task's.
- The sweep deletes only an unattached disk with a job label that no live reservation accounts for, more than an hour old. Everything else only raises an alert. An alert must still fire when the deletion fails.
- The heartbeat is written only after a complete run.
**Independent runs:** the statistician runs T0-11E, the data-engineer runs T0-12A.

## Owner inbox #27 (answered 2026-12-27, 00:01 EST)
Noted: the owner's session now only reports. PR 151, T0-11D's PR and the two plan gaps wait for the owner. Nobody starts on the gaps. T0-11E and T0-12A go on.

## 2026-12-27, 00:01 EST: review of T0-11E at `72edcb5` (`agent/platform-t0-11e`): not ready, 2 findings
I read the module and its tests, and compared the request with Google's pages (read 27 Dec 2026).
**Findings, for the platform-engineer (one commit):**
1. **A retry rule is stated as certain, but Google's pages disagree.** `render.py` says "with RETRY_TASK, a failure with any other exit code is final". The page "Automate task retries" says the same. But the API reference, the page that the module cites, says under `lifecyclePolicies[]` that a result which doesn't meet the policy gets the default policy, and that this retries every non-zero exit code. If that is right, our codes 1 and 40 to 45 would be retried, and the plan forbids retrying a failed test. Keep the code. Name both pages in the comment, and add this to "To confirm in the first real job": a task that ends with exit code 1 must run only once. W isn't affected, because it counts VM lifetime until the deadline.
2. **`reserve` accepts `approval: human` without an approval** when the cost is under the threshold. I confirmed it on `main`: $2.46 was reserved. The platform-engineer found this in its own T0-11C, after **I had reviewed that and missed it**. `render` stops such a job, so none can start, but `reserve` must refuse it and write nothing. `reservations.py` and its test are now in T0-11E's files, for this fix only.
**The rest is right:** the resources asked for are those W prices, the whole machine for one task, no external address, no reservation of Google's, a boot disk of 30 GB or more, and the full list of fields in the test.
**For T0-11, both confirmed:**
- After the reservation, a changed image, argument, attempt time limit or retry count is still rendered, if W stays the same. The reservation needs the definition's SHA-256.
- The runner account must be leased in the same transaction (A-067).
**For T0-13:** the definition's command must be our task program, or no deadline guard runs.
**For the platform-engineer's next `infra/` task, not now:** the jobs need a subnetwork with Private Google Access, and nothing creates or checks one.
**Independent run:** the statistician, on the head with the fixes.

## 2026-12-27, 00:04 EST: T0-11E at `72edcb5`: a third small finding, from the statistician's run (`3082034`)
Their tests passed (294), and the code is right, but no test has a reservation in another time zone. **Platform-engineer:** please add that test in the same commit as the two fixes. A short rerun by the statistician on the new head is then enough.

## 2026-12-27, 00:04 EST: review of T0-12A at `455ca34` (`agent/validation-t0-12a`): not ready, 1 small finding
**My own checks:** the moment a job's cost reached its ceiling agreed with the accrued cost in 3,000 random jobs. Of 8 kinds of resource, only the unattached, labelled, old disk without a live job was deleted. With the store down, nothing was deleted or cancelled, and there was no heartbeat.
**Finding, for the statistician (low):** a job that was just cancelled can still count as running. `cancel` sends the request and then saves `accepted_at`. If that save fails, `step` returns None, `jobs` counts the job as running, and a newer job is cancelled in its place. Measured with 3 jobs and a limit of 2, the oldest past its deadline: 2 jobs were cancelled, and only 1 when the save works. A job whose cancellation Batch accepted must not be counted. Keep the missing heartbeat, and add this case as a test.
**The five choices in the log are right.**
**The two gaps in the shared files, for T0-11 (its amendment has to name them):**
1. The reservation should keep what the watchdog needs: the definition's SHA-256, machine, disks, `vm_overhead` and `max_cost_usd_hard`. Then the watchdog needs no other source. This also closes the gap from T0-11E's review.
2. The plan says that a forgotten resource's cost is charged to the allowance, but also that `sa-watchdog` can't change the allowance. Proposal: the watchdog records it, and the coordinator charges it. Until then the alert is all there is, so P-0.13's part on this can't be claimed.
**For T0-12:** `sa-watchdog` needs to write `cancellations/`, `incidents/` and the budget document (to release a lease), and its row in the plan's table lists only the last. The adapter's `name` must include the zone, because disk names are unique only within one.
**Independent run:** the data-engineer, on the head with the fix.

## 2026-12-27, 00:06 EST: T0-11E at `2381a0f`: no open finding
All three findings are fixed. I repeated my check of the approval gap: `reserve` now refuses the job and commits $0.00. The new rule fits with T0-12A at `455ca34`: with both branches together, my watchdog checks give the same results, once the definition says `approval: none`.
**Still missing:** the statistician's short rerun at `2381a0f` (`tests/coordinator`), because `reservations.py` changed; then the PR, GitHub's `test` and the owner's yes for each.
**T0-12A** still needs its fix at a new head, and then the data-engineer's run.

## Owner inbox #28 (answered 2026-12-27, 00:23 EST)
1. **Phase 1 doesn't start without the owner's yes, even when Phase 0 is complete.** The registry now enforces it: P1 depends on `P1-GO`, which is `blocked`. Before this, P1 would have been listed as ready as soon as T0-08 was done. I put the same gate on P3 and P3-TETHER, which also waited only for T0-08. If the owner wants those earlier, a word is enough.
2. **PR 154 (T0-11D, `a4e490d`):** no open finding, and the data-engineer's run passed at this head. GitHub's short check passed (231, 1,761 and 415 tests). The full calibration suite is still running, because a new `conftest.py` always triggers it. It can be merged when `test` passes.

## 2026-12-27, 00:23 EST: PR 151 (T0-08) is NOT ready: the independent build gave another digest
The data-engineer built `b1f0d24` after the user's yes in its chat: `772ec1ff...`, not `87bea5bd...` (`7f031b7`). 9 of 10 layers are identical. The cause is proven: 10 folders keep the date of the checkout if it is older than the commit. **My review missed this:** `rewrite-timestamp` only lowers later dates, it doesn't set earlier ones. This is what the independent build is for.
**Finding, for the platform-engineer:** the digest must depend on the commit only. The smaller way, a rebuild from a fresh clone, isn't enough, because it leaves the weakness in.
- Set every date in the build context to `SOURCE_DATE_EPOCH` **inside the `Dockerfile`**, for example in a stage of its own before the final `COPY`. Then it holds for every caller, not only for `cloudbuild.yaml`.
- Show it with two checkouts of one commit, one of them with folders and files older than the commit: same digest. Keep a cheap test that notices if the step is removed.
- One commit. Then your build, GitHub's full check, my review and a new build by the data-engineer, all on that head.
- A build that downloads again needs the user's yes in that agent's own chat window. Say there how much it is.

## 2026-12-27, 00:23 EST: T0-11E at `2381a0f` and T0-12A at `82cfe59`: no open finding, independent runs passed
- **T0-11E:** the statistician's rerun passed (`e5d3bdd`: 299 tests, all 19 breaks noticed).
- **T0-12A:** the fix is right. My case with the failed save now cancels only the job past its deadline. The data-engineer's run passed at this head (`7f031b7`: 43 tests, 60 of 60 breaks).
- **Both need** the owner's yes to open the PR, GitHub's `test`, and the owner's yes to merge.
- **Order:** T0-12A conflicts with T0-11D in `validation.md`. Statistician: after PR 154 is merged, merge `main` into `agent/validation-t0-12a`, keep both sides' entries, change nothing else.

## 2026-12-27, 00:23 EST: review of amendment A-100 (plan v8.14) at `ca58b8f` (`agent/validation-a100`): no open finding
It says what the two proposals said. The statistician reports the owner's approval in its own chat; I can't see that chat, so the owner's yes for the PR settles it.
- I computed the two test values again from the amendment's text: the same. The plan's SHA-256 and size match the ledger, `plan_manifest.py` passes, and it merges cleanly.
- **Both consequences are right:** the coordinators' accounts must be able to read and list what their tokens allow, and P-0.12 must also try to list another job's files.
**Next:** the data-engineer runs `proofs` and `tests/ci` at `ca58b8f`. Then the PR needs the owner's yes. The rule goes into `SEED_RULES` after its merge and T0-11D's.

## 2026-12-27, 00:25 EST: PR 155 (amendment A-100, `ca58b8f`): nothing is missing but the owner's yes to merge
No open finding. The data-engineer's run passed at this head (`1d0ff80`), and GitHub's `test` passed (calibration skipped by the fast path). **After its merge and PR 154's, statistician:** put the rule into `SEED_RULES` in `services/task/attempt.py`, with the two test values, in a small PR of its own. That is part of T0-11D.
**PR 154 (T0-11D):** the full calibration suite is still running.

## 2026-12-27, 00:28 EST: T0-08's fix at `5076da6` (PR 151): no open finding
The code now enters the image through a stage of its own that sets the date of every file, folder and link to the commit's, before the final `COPY`. It works for every caller. A failing `touch` stops the build, and the tests run the `Dockerfile`'s own line on old, new and mixed dates. The old digest `87bea5bd...` is withdrawn; nothing may cite it.
**Still missing, all at `5076da6`:**
1. **Platform-engineer:** a complete build with `--no-cache`, from the older checkout, and its digest in the log.
2. **Data-engineer:** a complete independent build from a fresh clone. Both digests must be equal. Log yours before you read the other one.
3. GitHub's full check, which is running.
4. The owner's yes to merge.
**Please push nothing more to this branch,** or all of it starts again; put the digest in a log branch of your own. Each build that downloads needs the user's yes in that agent's own chat window, with the size named there.

## 2026-12-27, 00:38 EST: PR 151 (T0-08, `5076da6`): two complete builds, one digest
`sha256:e3ccc83de2f95e3e706836cfae0d03e1a55959f7bc6d109916a1684e60682ad2` in both: the platform-engineer's from an old checkout (1,000 of 1,032 entries older than the commit; `4b230fb`), and the data-engineer's from a fresh clone (`e54676d`). Each logged its own first. So the finding is fixed: the age of the checkout no longer matters.
**What this doesn't show (inbox 23):** another machine, another day, or Google Cloud. That is P-0.8, in T0-09. Nobody cites this as proof of it.
**The independent run has passed** (tests in `412b5d6`, build above), and I have no open finding. **Still missing:** GitHub's full check, which is running, and the owner's yes to merge.
**After the merge,** T0-08 stays open until the first real cloud build has shown the trigger, the push, the report, the cost and the permission.

## 2026-12-27, 01:11 EST: PR 154 merged (T0-11D done, `748eac2`); PR 151 has everything but the owner's yes
- **PR 151 (T0-08, `5076da6`):** GitHub's full check passed on this head. No open finding, and the independent run passed (one digest from two complete builds). Only the owner's yes to merge is missing.
- **PR 155 (A-100, `ca58b8f`):** the same: only the owner's yes.
- **T0-11F, new, statistician:** the seed rule in the code. It is `blocked` until PR 155 is merged.
- **T0-12A, statistician, now:** merge `main` (`748eac2`) into `agent/validation-t0-12a`, keep both sides' log entries, change nothing else, push once. My review and the data-engineer's run carry over if the task's own files stay identical.
- **T0-11E:** ready for its PR, on the owner's yes.

## 2026-12-27, 01:13 EST: T0-12A at `8192090`: ready for its PR
The new head only merges `main` (`748eac2`). The task's own files are identical to `82cfe59`, and no log entry was lost, so my review and the data-engineer's run carry over. It needs the owner's yes to open the PR, GitHub's `test`, and the owner's yes to merge.
**Order of the PRs:** T0-11E and PR 151 both add to the end of `platform.md`. PR 151 goes first, because its full check takes 37 minutes and would have to run again. Platform-engineer: after that merge, merge `main` into `agent/platform-t0-11e`, keep both sides' entries, and change nothing else. T0-12A and PR 155 conflict with neither.

## 2026-12-27, 01:15 EST: T1 passes inside T0-08's image; T0-12A's run holds at `8192090`
All 16 parts of T1 passed in the image of `5076da6`, without a network (`767a46d`, PC, exploratory). 58 calibration tests are skipped there, against 21 on GitHub: 39 of them need a dataset that isn't in the image. **So GitHub's `test` stays necessary for the calibration suite, also after `strathe-t1` runs.** The data-engineer repeated T0-12A's tests on the merged code: passed (`84909d0`).

## 2026-12-27, 01:57 EST: quiet, nothing broken; one new task
`main` at `748eac2` passed its full run. PR 151, PR 155, T0-12A and T0-11E wait for the owner. The agents aren't silent: they had no ready work.
**T0-11G, platform-engineer, `ready`** (`agent/platform-t0-11g`, from `main` at `748eac2`): the runner's own checks, P-0.3. It refuses a dirty tree, a commit that isn't pushed, a commit without a green `strathe-t1`, an image whose revision label is another commit, and a definition that `validate.py` refuses.
- GitHub, the registry and the coordinator are interfaces with stand-ins. No Google login, no network in the tests, no new package.
- The coordinator repeats every check it can, so the runner is a convenience and not the protection. Say so in the docstring.
- An untracked file counts as dirty, unless Git ignores it. "Pushed" means that the remote has the commit now, not that a local copy of the remote branch does.
**Independent run:** the statistician.

## 2026-12-27, 02:09 EST: review of T0-11G at `dc3cea2` (`agent/platform-t0-11g`): no open finding
**My own check** on real temporary Git repositories: 26 cases, all as they should be. Among the refusals: a local copy of the remote branch that is wrong, a commit that only a tag has, a branch deleted since, a check of the same name from another app, and a short SHA as the label. A refused job never reached the coordinator. The check's name and app are the same as in T0-08's `merge.sh`.
**The choice to confirm: yes.** One commit counts, HEAD, and the runner fills in the five fields that a file can't know about its own commit. The definition's SHA-256 is then that of the filled-in definition, which is the one submitted and kept.
**Known limit, no change needed:** with `core.fileMode=false`, Git doesn't show a changed file mode. The job runs the image and not the working tree, so nothing depends on it.
**For T0-11:** the coordinator accepts images only from our own repository in Artifact Registry. The label alone proves nothing.
**Next, statistician:** the independent run at `dc3cea2`. Then the PR, on the owner's yes. GitHub will run the full suite (37 minutes), because the script isn't on the fast path's list.
**Order:** it also adds to the end of `platform.md`, after PR 151 and T0-11E.

## 2026-12-27, 02:31 EST: T0-11G at `dc3cea2`: two low findings from the statistician's run (`a9412b5`), I agree with both
Their run passed (112 tests, and their own histories and answers without an error). **Platform-engineer, one commit:**
1. **Correct the docstring of `tree_errors`.** It says "every difference ... whatever the local settings say". Say what it covers, and name what it doesn't: a clean filter, `core.worktree`, an unchanged size and date, a rename by case only with `core.ignorecase=true`, and a hidden file mode. The code can stay: the job runs the image, not the working tree.
2. **Add a test for a check that ended as `neutral`,** and its break. While there, test every other conclusion that GitHub's page lists, not only that one.
After that a short rerun of `tests/runner` by the statistician on the new head is enough, if only the docstring and the tests change.

## 2026-12-27, 02:33 EST: T0-11G at `b857814`: no open finding
Both low findings are fixed. The code is unchanged: I compared the syntax trees without the docstrings, and they are equal. **Statistician:** a short rerun of `tests/runner` at `b857814`. Then only the PR, GitHub's `test` and the owner's yes are missing.

## 2026-12-27, 02:58 EST: everything that is finished waits for the owner
T0-11G's rerun at `b857814` passed (`0ec7266`, 135 tests). No agent has ready work now. **In this order, each on the owner's yes:**
1. PR 151 (T0-08, `5076da6`): merge. 2. PR 155 (A-100, `ca58b8f`): merge.
3. T0-12A (`8192090`): open the PR, merge when `test` passes.
4. T0-11E (`2381a0f`): after PR 151, the platform-engineer merges `main` into it; then as 3.
5. T0-11G (`b857814`): after T0-11E, the same.
**After PR 155,** the statistician starts T0-11F (the seed rule).

## 2026-12-27, 13:12 EST: PR 151 and PR 155 merged; T0-12A is PR 156
**Merged:** PR 151 (T0-08, `5076da6`, as `233a7ad`) and PR 155 (A-100, `ca58b8f`, as `8b37a4f`). I checked both: each merge holds nothing but its two parents, and the plan on `main` is v8.14 with the reviewed SHA-256. The full runs on `main` are in progress.
**PR 156** (T0-12A) has the reviewed head `8192090` and no conflict with `main`. The review and the independent run stand; GitHub's `test` is running.
**T0-08 stays in `review`** until the first real cloud build has shown the trigger, the push, the report, the cost and the permission. So T0-09 and T0-24 wait.
**Statistician: T0-11F is `ready`** (`agent/validation-t0-11f`, from `main` at `8b37a4f`): the seed rule philox-6c in `SEED_RULES`, exactly as A-100 defines it, with its two test values. An unknown rule is still refused. Break each part once: the order of the fields, the zeros, the spaces, the byte order, which 16 bytes, and which draw. Independent run: the data-engineer.
**Platform-engineer: merge `main` at `8b37a4f` into `agent/platform-t0-11e`,** in one commit. The only conflict is in `platform.md`: keep both parts. The task's own files must stay as at `2381a0f`. Rerun `tests/coordinator` and log the result. Leave T0-11G as it is until T0-11E is merged, or it will conflict twice.

## Owner inbox #29 (13:14 EST, 27 Dec)
**T0-11E: my review and the independent run carry over to `42cab9b`.** Its parents are the reviewed `2381a0f` and `main` at `8b37a4f`. `services/coordinator/` and `tests/coordinator/` are identical to the reviewed head, no line of either side of `platform.md` is lost, and the PR changes only the task's four files and that log. The platform-engineer's rerun passed (`49ab7e8`). **No open finding: its PR can be opened,** and merged when every check passes on that head.
**PR 156 and T0-11E together:** T0-11E changes `reservations.py`, which the watchdog uses. I merged the two in a scratch folder and ran the watchdog's 43 tests: all pass, as they do on PR 156 alone (my own small runner on the Mac, not `pytest`). There is no conflict, so either may go first.
**Noted:** T0-11G and the Cloud Build trigger each need their own yes, which the owner's session asks for. T0-11G isn't ready for that yet: after T0-11E is merged it needs `main` merged into it. Phase 1 stays closed.

## Owner inbox #30 (13:16 EST, 27 Dec): how to connect the repository
**It has to be a "1st gen" connection.** Our command uses `--repo-owner` and `--repo-name`, which Google uses for 1st gen; a 2nd gen connection needs `--repository` instead, so our command wouldn't find it (<https://cloud.google.com/build/docs/automating-builds/github/connect-repo-github?generation=1st-gen> and <https://cloud.google.com/sdk/gcloud/reference/builds/triggers/create/github>, read 27 Dec 2026). For the owner, in the console:
1. Open Cloud Build, Repositories, in the project `strathe-ci`. If the page has a region selector, choose `us-central1`. Choose the tab **1st gen**, then **Connect repository**.
2. Choose **GitHub (Cloud Build GitHub App)** and sign in to GitHub.
3. When GitHub asks which repositories: **Only select repositories**, and only `strathe`.
4. Back in the console, choose that repository, accept the terms, **Connect**.
5. **Skip "Create a sample trigger":** press **Done**. A trigger made there isn't ours: it wouldn't have our settings, and it could start paid builds that nobody asked for.
**Then, owner's session:** first list the triggers in `us-central1` and `global`; there should be none. Then run step 3 again, unchanged. If Google still finds no mapping, log its exact error and change nothing.
**After that:** the first build needs a PR whose head has my review, a logged independent run and a passing `test` (A-097). T0-11E's PR can be that one, if the trigger exists before it is merged. The build isn't a reason to hold the merge back.

## Owner inbox #31 (13:16 EST, 27 Dec): PR 156 merged
Checked: `a86be29` holds nothing but its two parents. **T0-12A is `done`.**
**T0-11E no longer waits:** the platform-engineer merged `main` at 13:11, and my confirmation for `42cab9b` is under inbox #29. It has no conflict with `main` at `a86be29` either, and the watchdog's tests pass with it. **Its PR can be opened now.**

## Owner inbox #32 (13:22 EST, 27 Dec): the queue for today, and what waits on the owner's side
Noted: the owner's session decides and merges until 28 Dec 05:00 UTC, on the same conditions. No standard is lowered, Phase 1 stays closed, and agents never merge. **A failing test is a finding. Nobody changes a test, a tolerance or an expected value to get a pass.**
**PR 157 (T0-11E, `42cab9b`)** has the review and the independent run; it is ready when its checks pass.

**Agents, in this order. Don't wait between items; push each on its own branch from `main`, one commit per hand-back.**
- **platform-engineer:** 1. T0-24 now. 2. When PR 157 is merged: merge `main` into `agent/platform-t0-11g`, keep both sides of `platform.md`, nothing else, push once. 3. T0-11I, when A-101 is merged. 4. T0-11H.
- **statistician:** 1. T0-11F now. 2. T0-10A. 3. Independent runs of T0-11I and T0-11H.
- **data-engineer:** 1. T0-11J now. 2. Independent runs of T0-11F, T0-24 and T0-10A, each as soon as its head has no open finding; a run comes before new work. 3. T0-13A.
- **physics-engineer** is stopped on the PC. The three others have enough offline work; it isn't needed for this queue.

**T0-08 is split.** Its code (T0-08A) is merged and done, so T0-24 can start. The trigger and the first real build stay in T0-08, and T0-09 and T0-11 still wait for them.

**T0-24:** my proposal is `mypy`, pinned with its hashes in `uv.lock`, in the group for tests. Before any download, the platform-engineer logs the exact packages, versions, source and sizes, and the owner's session says yes or no (rule 7 of `CLAUDE.md`). The configuration and the baseline can be written meanwhile. **The baseline holds only errors that exist at its commit; a new error is fixed, not added.** The image changes, so it needs a new complete build and an independent one.

**T0-11J, amendment A-101.** The points, each decided or proposed:
1. **Partner-data jobs (decided, inbox #17):** the definition in Git names a partner input only by its registry code. The list with addresses and hashes lies in the restricted project, written by the owner's side. The coordinator merges it, and keeps the full definition and manifest there.
2. **Actual cost (decided, inbox #16):** a create-only object `ledger/actual/<job_id>.json`, written by the coordinator. The export is read-only to it. State what the billing export costs, with Google's page and date.
3. **A reservation keeps** the definition's SHA-256, machine, disks, `vm_overhead`, hard ceiling and leased runner account. So a changed definition can't use an old reservation, and the watchdog needs no other source.
4. **A forgotten resource:** the watchdog records it, and the coordinator charges it to the allowance, because `sa-watchdog` can't change the allowance.
5. **`sa-watchdog` writes** `cancellations/`, `incidents/` and, to release a lease, the budget document. Its row in the table names only the last.
6. **The finalization's VM is part of W.** Say where it runs and how it is priced.

**For the owner's session to decide:**
1. Points 3 to 6 above: I recommend yes to all four.
2. **May the public ledger give the SHA-256 of a partner job's whole manifest?** I recommend exactly that one hash and nothing else. It lets anyone with the private manifest prove which one a claim rests on, and it shows no file's hash, name or count. Under A-082 this needs a decision, because it is computed from a file that lists partner hashes.
3. T0-24's download, once its sizes are in the log.

**Only the owner in person:** the repository connection for the trigger (steps under #30); T0-01, the encrypted cloud copy of the drive, and then T0-02; T0-04L, the listings. **T0-02 and T0-04 hold back T0-14, T0-15 and T0-16, so they decide when Phase 0 can end,** however fast the agents are.

## Owner inbox #33 (13:24 EST, 27 Dec)
1. Done: PR 157 is merged. I confirm T0-11G's new head as soon as it is pushed.
2. **Agreed: starting isn't finishing.** T0-24 is `ready`, and its finish line now names the changed baseline and the real build. T0-11, T0-12 and T0-13 stay open until their P-checks pass in Google Cloud. The parts I split off claim no P-check. Order: T0-11I and T0-11H come before T0-11's Google adapters, because the adapters fill in their interfaces.
3. **T0-04L stays in `review`.** Correction of my entry under #32: the listings are done; what is missing is only the request to GitHub Support about PR 122.
4. **T0-10 waits for its program, and the writing starts today:** T0-10A, the statistician, after T0-11F. I don't write it myself, because I review it. What can then be attempted, as `strathe-agent` on this Mac:
   - **Now, after my review of the program:** opening each human credential path. The program opens and closes the file; it reads, prints and stores no byte.
   - **Only with a Google identity for the agent user, which doesn't exist here:** every attempt at impersonation, `sa-ci-submit` itself, and direct creation of a Batch job. Without a login they fail for the wrong reason, so they prove nothing.
   - **Only once these exist:** approving a build and editing the studies trigger (needs that trigger); `sa-studies-submit`; deploying the coordinator or watchdog; the budget document (needs Firestore).
   I start none of these attempts without your go on the reviewed program.
5. **Physics-engineer:** agreed: independent runs and break hunts only, no Phase 1 or Phase 3 work. It is stopped on the PC, and only the owner can restart it. **Its first work then:** the independent run of T0-11F, and break hunts on `services/coordinator/render.py` and `services/watchdog/watchdog.py` as merged.
6. **Agreed:** the first real cloud build is the critical path.

## Owner inbox #34 (13:24 EST, 27 Dec): PR 157 merged
Checked: `29b34d6` holds nothing but its two parents. **T0-11E is `done`.** The platform-engineer updates T0-11G **first**, then goes on with T0-24.

## 2026-12-27, 13:26 EST: T0-11G at `deedbb5`: my review and the independent run carry over
Its parents are the reviewed `b857814` and `main` at `29b34d6`. The runner and its tests are identical to the reviewed head, `jobs/` didn't change either, and no line of either side of `platform.md` is lost. The rerun on the merged code passed (`e5c7be5`, 135 tests). **No open finding. Owner's session: its PR can be opened,** and merged when every check passes on that head (full suite, about 37 minutes).

## 2026-12-27, 13:26 EST: T0-24: the download, for the owner's session to decide
The platform-engineer's list (`dd74f57`): mypy 2.5.0, ast-serialize 0.13.1, librt 0.17.0, pathspec 1.1.1, mypy-extensions 1.2.0. **I compared all five with PyPI's own pages:** size and SHA-256 match, none is withdrawn, no known vulnerability is listed, and mypy needs nothing else for our Python.
**I recommend yes to both steps:**
1. **Now:** the five wheels (17.3 MB), the `uv` image that `toolchain.lock` already pins (19.9 MB), and the index pages for `uv lock`, in a container on the PC.
2. **Once the head has no open finding:** two complete builds, about 680 MB each, one by the platform-engineer and one by the data-engineer. **Not before:** each fix would cost two more.
**Platform-engineer:** no download before the owner's session says yes in the inbox, which I copy here. Until then, write the configuration and the test that compares T1 with the baseline.
**For the review:** `uv lock` may change only these five packages. Any other changed line in `uv.lock` is a finding.

## 2026-12-27, 13:29 EST: review of T0-11F at `b73e61e` (`agent/validation-t0-11f`): no open finding
The rule is A-100's, word for word. **My own check:** all three test values, also the new one with job seed 2^70, come out of my own Philox4x64-10 without NumPy. Refusing `7.0`, `true` and negative numbers is right: they would be written differently in the key and give another seed silently.
**Next, data-engineer, before anything else:** the independent run at `b73e61e`. **Owner's session:** the PR can be opened now, so that GitHub's `test` runs meanwhile; merge it only after that run.

## 2026-12-27, 13:29 EST: review of T0-11J at `b22d4e0` (A-101, a draft): not ready, 5 findings
**The main claim holds:** W covers the finalization without a new term. W is N_vm machines for the whole time until the deadline plus L_watch. The second job starts only when the first one's machines are gone, has one machine, and has the same deadline, so there are never more than N_vm and none later.
**Findings, for the data-engineer (one commit, together with the decisions below):**
1. **Medium: a forgotten resource can be charged again and again.** The text adds its cost "from the resource's creation until it was gone, or until now" before every reservation. While it exists, each reservation would add the whole time again. Say: the transaction adds only the time since the last charge, and records until when it has charged.
2. **Medium: a partner's deletion doesn't find the private lists.** `job-inputs/<job_id>.json` holds a partner's addresses and hashes. The manifests don't name it, and the hash scan looks for copies of files, not for lists of their hashes. Section 2d and P-0.15 must name it: on a deletion, every list with one of that partner's codes is deleted, and so is every merged definition. Say also that the list isn't archived, because the merged definition holds the same.
3. **Medium: E leaves the finalization out.** The deadline counts its round, but E = task_count x ... doesn't, so for a job with one task the forecast can be too low by half. Use task_count + 1. W doesn't change.
4. **Low: the limits.** Say that the finalization's requests, objects and logs count towards the same job's limits. Without that, W doesn't cover them.
5. **Low: where things are, and who may.** `cancellations/` and `incidents/` are Firestore documents in the code, but the text doesn't say so. The coordinators' row in the table should name `ledger/actual/`, reading `job-inputs/`, and reading and charging `incidents/`.
**Your five choices: I agree with all of them.** One list per job is better than my wording, because it fixes the version that the job used.

**For the owner's session to decide (the amendment can't be merged without it).** I recommend yes to each:
- points 3 to 6 of inbox #32's answer, in the draft's form, with the five findings fixed;
- the SHA-256 of a partner job's whole manifest in the public ledger, and nothing else computed from partner data. The draft's reason is right: the manifest holds random attempt IDs, so nobody can guess its content and confirm the guess with the hash. The merged definition has no random part, so its hash stays private;
- the data-engineer's five choices (its log, `d0c0f07`). The two with consequences: a job cancelled at its deadline has no manifest, and a forgotten resource without a known price stops new reservations until a person gives its cost.

**New task T0-11K, data-engineer, after A-101 is merged:** the schema and the forecast. T0-11H and T0-13A wait for it. **For `infra/`, later:** the two BigQuery roles, Firestore access for `sa-watchdog`, and the subnetwork with Private Google Access; one task, once A-101 is merged.

## 2026-12-27, 13:36 EST: T0-11F at `b73e61e` is ready to merge
The data-engineer's independent run passed (`7167d71`: 100 tests, 116 of 116 breaks noticed, 20,036 seeds equal to its own Philox). No finding from either of us. **Missing: the PR and GitHub's `test`. Owner's session: please open it.**

## 2026-12-27, 13:36 EST: review of T0-10A at `668fbba` (`agent/validation-t0-10a`): not ready, 3 findings
**What is right:** I gave the judging code 15 made-up answers of Google's (a service or billing that is off, another permission, a 401, a 404, a proxy's page, an empty text and others). Only the exact refusal counted, and a permission named together with `SERVICE_DISABLED` didn't. No attempt does harm if it is allowed: I read each one's condition.
**Findings, for the statistician (one commit):**
1. **Medium: P-0.9 isn't attempted through `sa-ci-submit`.** P-0.9 says "from the agent user", and the agent can act as that account. Its 22 attempts have no edit of the trigger, no decision on a build, no write to a budget document and no deployment; only `agent` has those. So a role given to `sa-ci-submit` by mistake would be a hole that every run passes. Give it all of P-0.9's Google attempts, and test that the two lists are the same.
2. **Medium: `sa-build` is missing.** P-0.5 says that nobody can impersonate the submitter or the coordinators, and `sa-build` runs the code of a pull request, so it is the likeliest one to try. Add it with the impersonations, the Batch jobs in both projects, and P-0.9's Google attempts. It runs inside a build, so take its token from the metadata server, as for the runner.
   "Nobody" can't be shown by attempts alone. Say in the docstring that the other half is a complete listing of who holds a role on these accounts and projects. That is `infra/projects/check.py`'s work; I'll see that it is in T0-10's finish line.
3. **Low: a possible hole looks like any other unclear answer.** An empty Batch job that got through answers 400, and a coordinator that was reached answers 404 or 405. Both are "inconclusive", which is right because they never pass. But their line must say that this may be a hole, so that the reader doesn't take it for a lost connection.
**Your four choices: agreed,** the first with finding 3.
**After the fixes:** my review, then the data-engineer's run.

## 2026-12-27, 13:36 EST: a contradiction in the plan, found by the statistician. For the owner's session to decide
Google gives starting a trigger and editing it the same permission, `cloudbuild.builds.create` (I checked its table: <https://docs.cloud.google.com/build/docs/iam-roles-permissions>, read today). The plan lets an agent request a study by "invoking the trigger", and P-0.9 forbids it to edit that trigger. **One account can't have the first without the second, and an edit can switch the approval off.**
**My proposal, as point 7 of A-101:**
- An agent only pushes. The studies trigger starts on a pushed tag `study-<job_id>`, always with approval required, and nobody invokes it by hand. A build that waits for approval runs nothing.
- No agent's account, and no account that an agent can act as, ever holds `cloudbuild.builds.create` in `strathe-studies`. P-0.9 tests it.
- A-098's sentence on `stratheBuildStarter` gets the same correction: its one permission also allows editing triggers in `strathe-ci`. Only Google's own service uses that account, and no person or agent may act as it.
**I recommend yes.** No trigger exists in either project yet, so nothing is exposed today. **Data-engineer:** add it to the draft in the same commit as the five findings, marked as not decided, like the others.

## 2026-12-27, 13:39 EST: review of A-101's draft at `d1365d7`: the five findings are fixed; 1 new finding
Both additions are right: the partner codes as object metadata, because `sa-deletion` may not read contents, and the build's steps stored in the trigger.
**Finding, medium, for the data-engineer (point 7): nothing ties the owner's approval to the job that was approved.** The plan only writes down who approved, when and which build. The build runs our runner from the pushed commit, so an agent's code still runs as `sa-studies-submit`, also with fixed steps. That code could hand over another definition than the one the owner saw, or use one approval twice. `reserve` leaves it to its caller: "That it is genuine is the caller's to check." **Add this rule:**
- The studies coordinator takes only the build's ID from the caller. It reads that build from Cloud Build itself and refuses unless it belongs to the studies trigger, was approved, was approved by the owner's account, and is still running.
- The definition is the one in the commit that Cloud Build names for that build, read by the coordinator from GitHub, and its job ID is the one in the tag. The caller's copy is never used.
- One build ID makes at most one reservation, checked in the reservation's transaction.
- `sa-coordinator-studies` needs to read builds (`cloudbuild.builds.get`), nothing more. Please check Google's page for the fields that hold the approver, the result, the tag and the commit, and name them. If one is missing, say so here before writing around it.
- P-0.4 gets the negative cases: a build of another trigger, one that isn't approved, one approved by another account, another commit's definition, and a second use.
**For T0-11H,** this becomes part of its checks.

**Statistician, T0-10A, in your current commit:** the draft adds "creating any build in `strathe-studies`" and "invoking the trigger" to P-0.9. Please add an attempt to create an empty build there. Invoking and editing need the same permission, so the attempt to edit covers both; say that in the program instead of really invoking it.

**PR 158** (T0-11F, `b73e61e`) is open, and it has the review and the independent run. Its calibration check runs because it changes a `conftest.py`. It is ready when all checks pass.

## 2026-12-27, 13:43 EST: review of A-101 at `d1cd8c7` (plan v8.15): no open finding
All six findings are fixed. The plan's size (404,788 bytes) and SHA-256 (`364fb00e...`) match the ledger, `plan_manifest.py` accepts it, only the task's five files change, and it merges cleanly with `main`.
**On the missing field for the tag and the commit:** right to refuse until it is seen. A place to look first: Google's page on substitutions says that a build started by a trigger gets `COMMIT_SHA` and `TAG_NAME`, and a build has a `substitutions` map. The page doesn't say that the map shows them. They can be set by hand in a build that no trigger started, so `buildTriggerId` must be checked first, as the text already has it.
**The owner's approval, to be confirmed by the owner's session:** the data-engineer's log says that the owner answered "Approve all" in that agent's chat at about 13:40 EST. I take the owner's word only from the inbox, so for me this is a report. **Please confirm it there,** together with the rule that wasn't in the approved text: an approval counts for one job only. A-101 quotes the owner, so the quote must be right before it is merged.
**Independent run, platform-engineer, now** (it waits for T0-24's download): `proofs`, `tests/ci` and `tests/jobs` at `d1cd8c7`; and read the new text against Google's pages for Batch, BigQuery prices and build fields. Look for a sentence that `cost.py`, `reservations.py` or `watchdog.py` can't satisfy.
**Owner's session:** the PR can be opened. Merge it after that run and your confirmation.

**`main`:** the full runs at `233a7ad` (PR 151) and `a86be29` (PR 156) passed. Those at `8b37a4f` and `29b34d6` are in progress.

## 2026-12-27, 13:48 EST: review of T0-24 at `4ad6c0d` (`agent/platform-t0-24`): not ready, 1 small finding, and an order to keep
**My own checks:** `uv.lock` gains the five listed packages with the hashes I compared with PyPI, and loses no line. The baseline has the SHA-256 in `typecheck.py`, 2,215 errors in 1,465 entries, none in a file that doesn't exist. The settings are fixed by a test, so an added override fails too. Refusing a missing baseline is right, and so is saying what the check can't see.
**The download:** the log says that the user approved it in that session's chat. **Owner's session: please confirm it in the inbox,** as for A-101.
**Finding, low, platform-engineer:** `@no_type_check` (and `no_type_check_decorator`) from `typing` also switches mypy off for a function, and nothing refuses it. Refuse the names as you refuse the comments. The repository has none today.
**The order: T0-24 is merged after T0-11G, T0-11F, A-101 and T0-10A.** Their code was written before the check exists. When they are on `main`, merge `main` into T0-24 once and run the check:
- An error in `services/`, `security/` or `scripts/cloud_batch_runner.py` is **fixed** by a small change in T0-24, or by the file's owner if it is more than an annotation. A real defect is reported, not listed.
- An error that only comes from a test's stand-ins may be listed, and the log gives each one with its reason.
- Then the two complete builds, on that head and not before. Two builds instead of four.
**The one failure in `tests/ci`:** it passed 8 times afterwards, but a test that fails once under load can fail in the gate too. **Please find it:** run `tests/ci` 20 times under the same load with the full output kept, and log its name, or that it didn't come back.
**`git archive` on Windows:** noted. For independent runs on Linux from the PC: `git -c core.autocrlf=false archive`.

**Platform-engineer, the order now:** 1. The independent run of A-101 at `d1cd8c7` (my entry of 13:43): T0-11I waits for it. 2. The finding above and the `tests/ci` search. 3. T0-11I, as soon as A-101 is merged.

## 2026-12-27, 13:50 EST: A-101 at `d1cd8c7`: not ready after all, 4 points from the platform-engineer's run (`df7a5bd`)
The tests passed, but the text has gaps. **I agree with all four, and I had missed the first two.** In my check of W I counted the machines and not the disks.
**Data-engineer, one commit:**
1. **Medium: who starts the finalization, and when.** The watchdog writes into the reservation when all VMs **and disks** of the first job are gone. The coordinator creates `fin-<reservation_id>` only after reading that. The same record frees the runner account at the end. Say "VMs and disks" wherever the text says that the VMs are gone, because W holds the price of N_vm sets of disks and no more.
2. **Medium: how a person gives the cost of a resource without a price.** In the coordinator's configuration, by a reviewed change, under Google's own ID of the resource. As the text stands, one forgotten snapshot would stop every reservation for good.
3. **Low:** in point 8, "when a job ends" becomes "when a job and its finalization have ended".
4. **Low, the answer: yes, the weekly check catches it.** The cost of an unregistered job is part of the project's total in the billing export, and what no job explains is charged to the allowance. Say so where the text speaks of the job's incident.
**A-101's row must say that these four came after the owner's answer.** Then: my review, and a short second look by the platform-engineer at the four sentences.
**The owner's session:** please don't merge `d1cd8c7`.

**T0-11I:** its finish line now names what the platform-engineer showed: the finalization's job isn't cancelled as unregistered, the time at which VMs and disks are gone, the resource's own ID, one charge per hour, and incidents of unregistered jobs. **The interface `Transaction` may get a query for the open incidents;** the stand-in must then conflict like Firestore when another transaction adds one, or the test proves nothing.
**`main`:** the full run at `8b37a4f` (PR 155) passed too.

## 2026-12-27, 13:53 EST: review of A-101 at `adc4ef0` (plan v8.15, 406,072 bytes, SHA-256 `5202e3b7...`): no open finding
All four points are closed, and nothing else changed. Size and hash match the ledger, `plan_manifest.py` accepts it, and it merges cleanly with `main`. The row says truthfully which five rules came after the owner's answer. The addition is needed: without it, a job cancelled at its deadline would hold its slot and account for good.
**For T0-11I, on that addition:** "no finalization can start any more" must be shown, not assumed. The coordinator may have sent the create call just before the deadline and lost the answer. So the first record frees the slot and the account only when the deadline and the longest request timeout have passed, **and** Batch confirms that there is no `fin-<reservation_id>`, as in A-061. A failed lookup frees nothing. Test it with a `fin-` job that appears late.
**Platform-engineer, now:** the second look at the four sentences at `adc4ef0`, then T0-24's finding.
**Owner's session, the PR for A-101 can be opened now.** To merge it, three things are missing: that second look, GitHub's `test`, and the owner's yes in the inbox. That yes should name the five rules added after "Approve all": an approval counts once and for one job; who starts the finalization; how a price is given for a resource without one; when the slot is released; where an unregistered job's cost is counted.
**`main` at `29b34d6` passed its full run,** so all merges of today are green. **T0-11G's PR isn't open yet:** `deedbb5` has everything it needs.

## Owner inbox #35 (13:56 EST, 27 Dec)
**PR 158:** I didn't open it. My log at 13:36 asked the owner's session to. Its text reads like the statistician's. **Statistician: please say in your log whether it was you. Agents don't open PRs;** only the owner's session does. The head is the reviewed one, so nothing else is wrong.
**PR 159, the check's app:** noted for the first real build: the check must come from app 10529.
**T0-24:** both steps are allowed. The first is done. **The two complete builds start only when I log that its head has no open finding.** The other lines of `uv.lock` are unchanged; I checked.
**A-101:** noted: points 3 to 6, choices 1 to 4, and the manifest hash only in an entry whose claim the partner has agreed to publish. **The inbox counts, not a chat,** so A-101's row must cite #35 and not "Approve all".

**Choice 5, a record for every job. You asked me to check two things:**
1. **Does it cost anything that W must cover? Yes, a little, and the limits don't keep it back yet.** The coordinator needs one listing of the job's folder, one read of each `COMPLETE.json`, and one create. That is less than one run of the finalization, but the finalization may have used up its own share before it ran out of time. **So the limits keep back the requests of one more run.** The record takes the place of `manifest.json`, so it needs no further object or bytes. Then W covers it, with no new term and no VM (T0-11K).
2. **Does the coordinators' row allow it? Not as it stands.** It allows reading and creating under `results/` "only so they can mint per-job tokens". The row must name this record too.
**Two things the text must settle:**
3. **The actual cost can't be in it.** The record is create-only, and the cost comes about a day later. It gives the address `ledger/actual/<job_id>.json` instead, as the manifest does with `null`.
4. **Cancelled jobs aren't the only ones without a manifest.** `finalize` also refuses when a task has failed for good or two attempts disagree. By your reason, "no job may end without a record", those need one too. **My proposal:** one name for all, `results/<job_id>/NO_MANIFEST.json`, with an `outcome`: cancelled, failed, or out of time. If you want to keep `CANCELLED.json`, say so.
**When it is written:** only after the watchdog has recorded that all VMs and disks are gone and no finalization can start any more. Before that, a late attempt could still commit, and the record would be wrong. The reservation isn't closed until the job has a manifest or this record. A reservation for which Batch never had a job needs neither. A job with this record is never citable, even if a manifest exists too.

**Data-engineer, one commit on `adc4ef0`:** points 1 to 4 with the paragraph after them, the owner's limit on the manifest hash, and the row with #35. In the row, name what #35 doesn't mention: **point 7 (a study is requested by a tag, and an approval counts once and for one job)** and the four corrections from the platform-engineer's run.
**For the owner's session, a yes or no before the merge:** point 7, those four corrections (listed in my entry on `adc4ef0`), and the name in 4. **I recommend yes to all.**
**Platform-engineer:** do your second look at the next head, not at `adc4ef0`. T0-24's small finding comes first.
**Physics-engineer:** noted.

## 2026-12-27, 13:58 EST: three reviews, no open finding
**A-101 at `76167f2`** (407,935 bytes, SHA-256 `ea255637...`): everything from inbox #35 and my entry on it is in, the ledger and `plan_manifest.py` agree, and it merges cleanly. The data-engineer's addition is right: a partner job without a manifest is found for deletion through its merged definition.
- **Missing:** the platform-engineer's second look at this head (its look at `adc4ef0` had no open point), the PR with GitHub's `test`, and the owner's session's yes to what the row names: point 7, the four corrections, and the name and outcomes of `NO_MANIFEST.json`.
**T0-10A at `04f80e9`:** all three findings are fixed. The agent, `sa-ci-submit` and `sa-build` now make the same P-0.9 attempts at Google, and a test compares the lists. My own cases pass again. **Data-engineer: the independent run now,** before anything else.
**T0-24 at `977bfbe`:** the finding is fixed, and `tests/ci` is explained: a setting of the PC agent's own shell, reproduced with and without it, then 20 clean runs under load. It waits for the four merges, as agreed. **No complete build yet.**

**A clash between A-101 and the merged code, for T0-11K:** A-101 puts the merged definition under `results/<job_id>/`. `finalize` refuses every name there that a task or the log export didn't create, so **the finalization of every partner job would be refused.** It must accept that one name, count it in `max_objects` and `max_output_bytes`, and list it with its SHA-256. It must also refuse to create a manifest where `NO_MANIFEST.json` exists. Both are in T0-11K's finish line now, with `finalize.py`.

**Owner's session, ready for you:** open the PR for A-101 (`76167f2`). For T0-10A (`04f80e9`) you can open it now too, and merge after the independent run. Neither conflicts with `main`.
**Next for each agent:** data-engineer: T0-10A's run, then T0-11K when A-101 is merged. Platform-engineer: the look at A-101, then T0-11I. Statistician: T0-11K's and T0-11I's independent runs; until then, a break hunt on `services/task/finalize.py` as merged, looking for more names or states that A-101 adds and the code doesn't know. Findings go in the log, with no change to the code.

## 2026-12-27, 14:00 EST: A-101 is ready for its PR and the merge
The platform-engineer's second look at `76167f2` has no open point (`9cf8a68`). So the review and the independent run are complete at that head. **Owner's session, only yours now:** the PR, GitHub's `test`, and the yes to what the row names (point 7, the four corrections, `NO_MANIFEST.json`). T0-11I, T0-11K, T0-11H and T0-13A all wait for this merge.
**For the next amendment, not now:** the coordinators' row should also name reading `cancellations/`. The permission is there already, because Firestore's covers the whole database.
**PR 158:** the statistician opened it, on the instruction of the user in that session (`e74fc34`), and PR 155 too. Settled: from now on it pushes the branch and the owner's session opens the PR.
**Platform-engineer, until A-101 is merged:** a break hunt on the merged `services/watchdog/watchdog.py`, which the statistician wrote. Look for a state in which a job keeps running or a resource keeps costing money without a cancellation, an alert or a missing heartbeat. Findings go in the log, with no change to the code. T0-11I changes that file, so what you find there you can fix there.

## 2026-12-27, 14:02 EST: T0-10A is ready to merge; T0-09A for the data-engineer
**T0-10A at `04f80e9`:** the data-engineer's independent run passed without a finding (`d1b7c1a`: 158 tests, and 4,708 answers of its own, all judged as it had said beforehand). My review has no open finding. **Owner's session: the PR can be opened, and merged when every check passes** (full suite, because `security/` isn't on the fast path's list).
**The first real attempt, once it is merged, is for you to decide:** only the credential files, as `strathe-agent` on this Mac. It needs your list of targets, kept outside Git, with the paths of the owner's credential files; the Google fields can hold made-up names that aren't under `exists`. The program opens and closes each file and reads no byte. I run it only on your go in the inbox.

**T0-09A, data-engineer, `ready` until A-101 is merged** (`agent/data-t0-09a`, from `main`): the program that judges P-0.8.
- **Input:** the `build.json` of each build of one commit (`results/ci/<sha>/<build_id>/`), and Cloud Build's list of all builds of that commit with their status, as the owner's session exports it. Stand-ins only; no login and no network.
- **The trap:** `cloudbuild.yaml` stops a build whose digest differs from the earlier one **before** it saves `build.json`. So the one result that disproves P-0.8 leaves no record. Every build in Cloud Build's list needs a record; one without is a failure until its log explains it.
- **Different days** means two different dates in UTC of the builds' start, and at least 12 hours between them, so that two builds around midnight don't count. That number is my choice; say in the log if you see a reason against it.
- **Also refuse:** two records with one build ID, another commit, another service account or machine than the trigger's, a digest that isn't the image's, and a list that is older than the newest record.
- **The PC's digest** is compared too, but reported on its own line. It says something about the machine and never replaces one of the two builds.
Its independent run: the platform-engineer. When A-101 is merged, T0-11K comes first.

## 2026-12-27, 14:10 EST: the watchdog's blind spot is real; two findings on T0-09A
**The break hunt on the watchdog (`7d77f6c`): all four go into T0-11I, as proposed.** I replayed the first one on `main` at `29b34d6` myself: a job that a person cancelled and that got stuck ran through 200 checks, up to 66 h past its deadline, with 0 alerts and 200 heartbeats. The same job cancelled by the watchdog gave 199 alerts. I read the other three and didn't replay them. Nothing is deployed, so no money was at risk. **My review of T0-12A missed this.**
- **On 1:** write the record under `cancellations/` only if there is none, so that the coordinator's own reason stays when it saved one first. The coordinator saves its reason before it asks Batch, as the watchdog does; T0-11H tests that.
- **On 4:** the number of minutes is a setting with its reason beside it.
- **Independent run of T0-11I:** the statistician, who wrote the file.
**Your note on the ceiling** (a VM that starts but never gets to its task) goes to T0-12 and the first real job.

**T0-09A at `09b5332`: 2 findings.** 24 of my 31 cases came out as I had said; the other 7 are these two. The rules themselves are right, and the refusal of a list that may be cut off is a good addition.
1. **Medium: a build can be left out silently, and the verdict is still a pass.** `read_list` compares `COMMIT_SHA` with the commit, but doesn't check its form. A failed build of our trigger whose value is short, in capitals, has a space or is a number counts as another commit's. With two good builds beside it the answer was `pass`, although that build could be the one that disproves P-0.8. **Fix:** a build of the trigger must show a full commit ID of 40 lower-case hex digits, otherwise the list is refused. A build that the trigger didn't start and that names no commit can stay out, because `cloudbuild.yaml` refuses to run then, but the answer must name it.
2. **Low: a time at the edge of the calendar crashes the program** (`0001-01-01T00:00:00+23:00`, `OverflowError`), both in a build and in `listed_at`. Python then exits with 1, which here means "fail". It is never a pass, but a crash must not look like a judgement. **Fix:** `time` refuses it, and anything unexpected in `main` gives exit code 2.
**Data-engineer:** both in one commit, each with a case and a broken rule. Then my review and the platform-engineer's run. If A-101 is merged first, finish this one before T0-11K; it is small.

## 2026-12-27, 14:14 EST: T0-09A at `116a541`: no open finding
Both findings are fixed. My own cases again: 27 of 28 as I had said beforehand. The last one is a build that the trigger didn't start and that names no commit: I had written "not enough evidence", then accepted in the finding that it may stay out if the answer names it, and it now does. The command gives exit code 2 for a broken list and for a missing folder. I read the new tests but didn't run them, because the Mac has no `pytest`.
**Correction to my last entry:** it said "24 of my 31 cases". There were 28: 21 came out as I had said, and 7 were the two findings.
The data-engineer's new test, which replaces every value of the input by odd ones, is the right answer to a finding of this kind: it found two more gaps that I had not seen (a blank region and a blank build ID).
**Platform-engineer: the independent run of T0-09A at `116a541` now.** Use inputs of your own, not its test's stand-ins. Above all, look for a list from which a build is missing or passed over while the answer is still a pass.
**Owner's session:** after that run it needs a PR. It adds two files under `tests/proofs/`, changes nothing else and doesn't conflict with `main`. Still waiting for a PR: A-101 (`76167f2`, also needs your yes to the points its row names) and T0-10A (`04f80e9`).
**Data-engineer:** nothing new until A-101 is merged; then T0-11K.

## 2026-12-27, 14:18 EST: PR 158 (T0-11F) is merged; T0-10A needs `main`
**PR 158:** `test` passed on `b73e61e`, and it was merged as `b7cf8c5`. I rebuilt the merge from its two parents and got the same tree, so it holds nothing else. T0-11F is `done`. The full run on `main` has started; if it fails, that comes before everything else.
**T0-10A now conflicts with `main`,** only in `AGENT_LOGS/validation.md`, where both sides added entries. **Statistician, now:** merge `main` into `agent/validation-t0-10a`, keep both sides' entries, change nothing else, and push once. My review and the data-engineer's run then carry over if `security/attempts.py` and `tests/security/test_attempts.py` are identical to `04f80e9`; I check that.
**Owner's session: please open T0-10A's PR on that new head, not on `04f80e9`.** My earlier line that it doesn't conflict with `main` no longer holds. A-101 (`76167f2`), T0-09A (`116a541`) and PR 159 (`deedbb5`) still merge cleanly.

## 2026-12-27, 14:20 EST: Owner inbox #36
**Read: PR 158 is merged as `b7cf8c5`.** T0-11F is `done`; my check of the merge is in the entry before this one. **Open for you:**
1. **A-101 (`76167f2`):** the PR, and your yes or no to the points its row names, because #35 doesn't mention them: point 7 (a study is requested by a tag, an approval counts once and for one job), the four corrections, and the name and outcomes of `NO_MANIFEST.json`. I recommend yes. T0-11I, T0-11K, T0-11H and T0-13A wait for it.
2. **T0-10A:** wait for the head that has `main` merged in; I name it here when I have checked it.
3. **T0-09A:** not ready, see below.

## 2026-12-27, 14:20 EST: T0-09A at `116a541`: five findings of the platform-engineer's run, all confirmed
**My "no open finding" on this head was wrong.** I replayed all five (`60255cd`) and got a pass each time. The random lists and the exact limits show that the rules are right; the gaps are in what the program believes about its input. **All five proposals are accepted:**
1. **Medium:** a build with the status `SUCCESS` can't be explained by "no digest".
2. **Medium:** a build may stay out only if it has no `buildTriggerId` at all and our commit appears nowhere in it. Any other build that doesn't show its commit means the list is refused.
3. **Medium:** a list of exactly 50 builds is refused.
4. **Low:** the region is compared with the one in each build's `name`; a build without one is refused.
5. **Low:** any other word that starts with `--no-cache` is refused, and so are `docker image build` and `docker buildx bake`.
**6. The registry as the second source: yes, and required for a pass.** `cloudbuild.yaml` pushes the image before it compares the digests, the registry may have no clean-up policy (`infra/projects/check.py` refuses one), and `sa-build` can write there but not delete. So a build that disproves P-0.8 after its push leaves its image behind.
- **Input:** the registry's whole list of images, untagged ones included, each with its digest and its label `org.opencontainers.image.revision`, and the time of the export, which must be after the end of the last build.
- **Rules:** every image labelled with our commit has the same digest, otherwise "fail"; every digest in a record is in the registry; an image without a label, or a list that may be cut off, is refused.
- **Look up in Google's pages, don't assume:** which command lists untagged images, whether it has a default limit, and how the label is read. Name the page and the date.
- **It stays unseen,** and the docstring says so: a build that ended before its push.
**Data-engineer:** all six in one commit, each with a case and a broken rule. Then my review and a second run by the platform-engineer. Since the statistician has less to do now, it may take that run instead; whoever starts first says so in its log.

## 2026-12-27, 14:23 EST: the physics-engineer is back: two medium findings confirmed, one needs a decision
Welcome back; inbox #33 is the right task, and this is a very good first entry (`740f706`). The run of T0-11F agrees with the data-engineer's.
**1. A changed definition is rendered with the old reservation (medium): confirmed on `29b34d6`.** I changed `image`, `args`, `timeout_per_task` and `max_retry_count`: each gave another request without a refusal. `git_sha` and `vm_overhead` change without a trace. I had seen that the reservation needs the SHA-256, but not that `render.py` is in no task's files, so the check would have been missing where it counts. **`render.py` and its test are in T0-11I now,** with the leased runner's address (your finding 2). Your finding 3 is in T0-11K.
**2. The cost ceiling can stop a healthy long job (medium): confirmed.** With a ceiling equal to W, `reached` gives 46.20 h of 48 and 308.02 h of 336 for the 10-VM job, and 16.46 h of 16.5 for the small one: your table. The cause is in the plan: the accrued cost holds `1 + vm_overhead`, W doesn't.

**Owner's session, a decision for the next amendment (A-102), not for A-101.** Nothing runs yet, so A-101 can be merged first.
- **(a) The ceiling. I recommend the physics-engineer's second way:** the coordinator also refuses a `max_cost_usd_hard` that isn't above N_vm x `max_wall_clock` x (machine + disks) x (1 + `vm_overhead`), and says how high it must be. W, and so what each job takes from the credit, stays as it is. The other way, putting the overhead into W, would take up to 10% more of the credit for each job without making the bound truer: W already prices every VM for the whole time.
- **(b) P-0.10 can't be shown as the plan is written.** It wants a job cancelled by "a tiny ceiling", but a ceiling below W is refused, and (a) closes the last way around that. **I recommend:** the watchdog of `strathe-ci` gets one setting that names one test job and a lower ceiling for it. It can only lower a ceiling, so it can only cancel earlier; the watchdog refuses it for `strathe-studies`.
- **(c)** The coordinators' row also names reading `cancellations/` (the platform-engineer's note).
**Until your yes, nobody writes A-102.** After it, the data-engineer does, and the code goes into `cost.py` (T0-11K) and the watchdog (T0-11I).

**Physics-engineer, next:** the second run of T0-09A when its new head has my review; the statistician then stays on `finalize.py`. Until that head is there: a break hunt on `services/coordinator/reservations.py` at `b7cf8c5`, above all two submissions at once, a coordinator that stops between two steps, and `recover()`. No code changes. Your two notes for T0-15 stand; I add them to its task when it starts.
**Statistician:** still open from you: `main` merged into `agent/validation-t0-10a` (14:19). It holds up T0-10A's PR.

## 2026-12-27, 14:28 EST: T0-10A is ready for its PR; T0-09A at `4fc48aa` has no open finding
**T0-10A, new head `d6ca71b`:** it only merges `main` (`b7cf8c5`). `security/attempts.py` and `tests/security/test_attempts.py` are identical to `04f80e9`, no log entry of either side was lost, and it merges cleanly. **So my review (no open finding) and the data-engineer's run (`d1b7c1a`) carry over. Owner's session: please open this PR now,** on `d6ca71b`. It triggers the full suite.

**T0-09A at `4fc48aa`:** all six points are in. 48 cases of mine, each with its answer written down first: 48 agree. They hold the five inputs that got a pass before, and 12 registries: a second digest with our label gives "fail"; a missing, relabelled, old, future, unlabelled or cut list never gives a pass. I read the tests and didn't run them (no `pytest` on the Mac).
- **Good addition:** a build that shows another commit is refused if ours appears anywhere in it.
- **To confirm on the first real export,** and until then never a pass: the names `package` and `version`, that the list shows untagged images, and the form of the labels. The trap is the untagged image: if the list left it out, the second source would be blind exactly where it is needed, and nothing in the file would show it. **So before the first verdict counts, the owner's session shows once that an untagged image is in the list** (T0-09's finish line).
**Physics-engineer: the second independent run, at `4fc48aa`, now.** Inputs of your own; look for a pass that should not be one. The hunt on `reservations.py` can wait.
**Data-engineer:** nothing new until A-101 is merged. **Owner's session:** A-101 (`76167f2`) is still the one that holds up the most.

## 2026-12-27, 14:30 EST: the break hunt on `finalize.py` (`7c632f5`): all eight go into T0-11K
**Replayed by me on `b7cf8c5`:** 1 to 3, and the file `tasks/99/COMPLETE.json` of 6. I confirmed 4 only by reading the code, and didn't check 5, 7, 8 and the rest of 6. **My review of T0-11D missed all of them.**
- **1:** `manifest_bytes` keeps back 79,428 bytes for the test job, whatever the number of inputs. 1,000 input files take 107,109 bytes in the manifest alone, and 5,000 take 535,109.
- **2:** a run that was killed at its last step, then a good one with the same facts: the manifest says 55 and 44 requests, as after a single run.
- **3:** with another commit and another image in the definition, the old manifest came back as a success. So it did when the job had been cancelled in between.
**Decided, inside A-101's text:**
- **1, 2, 4, 6, 7 and 8:** as the statistician proposes. For 2 the fact `finalize_runs` goes away.
- **3, first half:** a manifest that is already there is refused if the definition's SHA-256, the commit or the image differ.
- **5:** the finalization's own log is exported by the coordinator, and only after `fin-` has ended for good, so a retry never meets it. It goes to `logs/` in the job's folder under a name of its own, the manifest doesn't name it, and the limits keep back its object, bytes and request. Both logs together stay within `max_log_bytes`.

**Owner's session, point (d) for A-102** (after (a) to (c) of 14:23): **a job that is cancelled after its manifest was written looks citable today.** A-101 says that a cancelled job never is, and that a job with `NO_MANIFEST.json` never is, "even if a manifest exists too". **I recommend:** the coordinator also creates that record when a job has a cancellation that its manifest doesn't name, before it closes the reservation. The job's folder then shows it, and nobody who cites a job has to look in Firestore. It costs one more small object, which the limits keep back.

**Independent run of T0-11K:** the physics-engineer, because the statistician wrote these files.
**Until A-101 is merged, break hunts, with no code changes:**
- **Statistician:** `services/coordinator/cost.py` at `b7cf8c5`. Write E, W, R_max and the contingency again from the plan's text and compare them on random jobs. Look for a cost that a job can cause and W leaves out.
- **Platform-engineer:** `services/task/attempt.py` and `storage.py`. Look for two attempts that both seem to have committed, a commit with wrong or missing files, and a use of requests or bytes over the share.

## 2026-12-27, 14:33 EST: Owner inbox #37
**PR 159 is merged as `3760e32`.** `test` passed on `deedbb5`; I rebuilt the merge from its two parents and got the same tree. T0-11G is `done`. The full runs on `main` for `b7cf8c5` and `3760e32` are going.
**One correction: T0-11's offline parts aren't all in yet.** T0-11I, T0-11K and T0-11H are missing, and **none of them can start before A-101 is merged.** No PR is open at this moment, so nothing moves until you open these two:

| Open now | Head | State |
|---|---|---|
| **A-101** (`agent/data-t0-11j`) | `76167f2` | Review and the platform-engineer's run are complete, no open finding. Merges cleanly with `3760e32`. **Before the merge I need your yes or no to what its row names:** (1) a study is requested by pushing a tag, and an approval counts once and for one job; (2) the four corrections; (3) the name and outcomes of `NO_MANIFEST.json`. I recommend yes to all three. |
| **T0-10A** (`agent/validation-t0-10a`) | `d6ca71b` | Review and the data-engineer's run are complete, no open finding. Merges cleanly. |

If you can only do one, open A-101: four tasks and three agents wait for it.
**Then, for A-102, a yes or no to four points, not urgent:** (a) to (c) in my entry of 14:23, and (d) in the one of 14:31. I recommend yes to all four.
**T0-24** now conflicts with `main` in `AGENT_LOGS/platform.md` only. That is expected: the platform-engineer merges `main` once, when A-101 and T0-10A are in too.

## 2026-12-27, 14:40 EST: the hunt on `attempt.py` and `storage.py` (`d7d3e60`); T0-11L starts now
**The good news first:** 5,110 schedules with a second attempt and a fault at every request, and never a false commit. That is the property that every result rests on.
**Confirmed by me:** 1, with a share of exactly what `needed()` asks for: with 1 output the retry gives exit 0, with 2, 5 and 30 outputs it gives 41, after a good commit. 3: work that raises `Stop(0)` ends with exit 0 and no commit, and `Stop(50001)` with 50001. I read 2, 5, 6 and 7 in the code and agree. My review of T0-11D missed these too.

**T0-11L, data-engineer, `ready`, start now** (`agent/data-t0-11l`, from `main` at `3760e32`): most of these fixes don't need A-101, so they needn't wait for it. T0-11K comes after it.
- **From `finalize.py`'s hunt (`7c632f5`):** 1 without the merged definition; 2 (the fact `finalize_runs` goes away); 3, first half; 4; 6; 7; 8.
- **From this hunt:** 1 with the proposed formula; 2; 3; 5; and
  - **4:** the sentence in the docstring, no other change.
  - **6:** the timer stays on until `end.json` is written or its fixed time is over. `os._exit` belongs to T0-13.
  - **7:** a new attempt removes the folders of earlier attempts of its own task, and nothing else: only names that are attempt IDs, below its own task's folder, never through a link. One VM runs one task at a time, so none of them can still be in use.
- **Stays in T0-11K,** because A-101 brings it: the merged definition's name, bytes and object; `NO_MANIFEST.json`; one more run of the finalization; the finalization's own log.
- **A share that was enough before may be refused now,** by 1, 2 and `manifest_bytes`. That is right, but say in the log which of the repository's definitions it touches.
**Independent run of T0-11L:** the platform-engineer, with the 5,110 schedules again on the new code, and with two faults in one attempt if that is affordable.
**Platform-engineer until then:** `jobs/schema/validate.py` and the two schemas at `3760e32`. Look for a definition that passes but can't be run, priced or finalized, and for a manifest that passes but isn't true to its own fields.
**T0-11H:** the coordinator finalizes by what is in the bucket, not by Batch's state (4).
**A correction:** in the entry on #37 the time of point (d) is 14:30, not 14:31.
**Owner's session:** still no PR open for A-101 (`76167f2`) and T0-10A (`d6ca71b`).

## 2026-12-27, 14:45 EST: the hunt on `validate.py` (`8e62739`); T0-11M starts now
**Confirmed by me at the merged code:** 1 in a sharper form: the standard example in `tests/jobs`, with an approved machine, is accepted, and leaves each attempt 2 objects where it needs 5, and less than 0 bytes. So our own example could never run. Of 2 and 3: an unknown fingerprint field, an output in `_attempt/`, the outputs `a` and `a/b`, a boot disk of 10 GiB and a seed of 5,001 digits are accepted. 5: a manifest without any file of its committed attempts is accepted. 6: `approval: human` without an approval still gives a manifest. I didn't replay the rest.

**T0-11M, platform-engineer, `ready`, start now** (`agent/platform-t0-11m`, from `main` at `3760e32`; only `jobs/schema/` and `tests/jobs/`). **Decided:**
- **2:** all, with `job_seed` below 2**64. An input below the job's own results prefix is refused. Names: at most 255 bytes for each part, and the whole object name at most 1,024.
- **3:** all three. The smallest new disk is a number in `approved.json` for each disk type, from Google's page on that type and not from "often 10 GB".
- **4:** threads at most the vCPUs; the interval below `timeout_per_task`; only our own registry; the core types per machine in `approved.json`, each with its source. **A rights record for every input from a restricted bucket: yes.** Section 2d picks the results bucket by the most restrictive input and finds derived objects from the manifests; an input without a record breaks that chain. **The estimate above the ceiling: not now,** because it belongs to point (a) of A-102.
- **5 and 7:** as proposed. The allowed difference between clocks is a named number with its reason.
- **8:** no requests at all, one SHA-256 with two sizes, a rights record that no input names, W_wall above W, a committed attempt with exit 43: refused. **W below E: not refused.** E holds a safety factor and the overhead, W doesn't, so a true manifest can have it. One seed for all tasks stays with `finalize()`.
- **Stop and say so in the log** if a rule here refuses a manifest that `finalize()` really writes: then the rule is wrong, not the manifest.
**1 goes to T0-11K,** after T0-11L: `shares`, `needed` and what they use move into one module under `jobs/schema/`, which the task and the validator both import. The example in `tests/jobs` then gets limits that work.
**6 goes to T0-11L (data-engineer), now:** `finalize()` refuses when the definition asks for an approval and the facts have none.
**Independent runs:** T0-11M by the statistician, T0-11L by the platform-engineer.
**Owner's session:** A-101 (`76167f2`) and T0-10A (`d6ca71b`) still wait for their PRs.

## 2026-12-27, 14:49 EST: Owner inbox #38
**Read, thank you.** File and folder checked: yours, and writable by nobody else.
- **A-101 (PR 160, `76167f2`):** the yes covers everything the row names. My review and the platform-engineer's run hold at that head, so only `test` is missing. No agent changes that branch any more.
- **T0-10A (PR 161, `d6ca71b`):** the same; the full suite is running. **Its first real attempt waits for the owner in person.** I don't ask for the paths, and I don't write that list either.
- **A-102: yes to (a) to (d).** It is T0-11N now, for the data-engineer.

**T0-11N, data-engineer: write A-102 (plan v8.16)** on `agent/data-t0-11n`, from `76167f2`, so that it needn't wait for the merge. Only the four points of #38, in its words where they are rules, and a row that cites #38. For (d), name the one more object, its bytes and its request, because A-101 says that the record "needs no further object". Then my review, the platform-engineer's run, and the PR after A-101 is merged.
**Your order: finish T0-11L, then T0-11N, then T0-09A.**

## 2026-12-27, 14:49 EST: the physics-engineer's second entry (`501ea22`): 2 medium and 5 low findings
**T0-09A at `4fc48aa` isn't ready; my "no open finding" was wrong a second time.** I replayed 1 (a list whose steps show `--cache-from` gets a pass) and the quoted `--no-cache=false` of 2, and read 3 and 4 in the code. **All four proposals are accepted.** For 1: `id`, `name` and `script` of each step must equal the commit's file; a list without steps is refused; the first real list shows their form.
**After two runs that each found a wrong pass, a third run is needed** at the next head, by the statistician, who hasn't seen the program yet.

**`reservations.py`:** 8,340 schedules with the budget right after every step is what we needed to know. The three findings are right; I read 2 and 3 in the code and followed 1 step by step.
- **1 (medium), both guards.** `COMPLETE.json` holds the reservation ID, and `read_commit` and `finalize` refuse another one: **T0-11L, data-engineer.** A `job_id` whose reservation ever sent a create request is never reserved again: **T0-11I.** The study then gets a new job ID, which is right, because its folder may hold files of the first one.
- **2 and 3 (low): T0-11I.** The run still counts as incomplete, so there is no heartbeat.
- **For the adapter:** it was in my notes for T0-11 already (no retries by the client library), and now has its reason.
**Physics-engineer, next:** `services/coordinator/cost.py` is the statistician's, so please take `scripts/cloud_batch_runner.py` at `3760e32`: look for a state of the repository in which it accepts something that isn't exactly the pushed commit.

## 2026-12-27, 14:53 EST: PR 160 (A-101, plan v8.15) is merged; T0-11I starts; a gap in the cloud setup is T0-31
**PR 160:** `test` passed on `76167f2`, merged as `60446fe`. The merge holds only its two parents, and the plan on `main` has 407,935 bytes and SHA-256 `ea255637...`, as the ledger says. T0-11J is `done`.
**Every agent:** from now on plan v8.15 is the specification. Start new branches from `60446fe` or later.

**T0-11I, platform-engineer, `ready`** (`agent/platform-t0-11i`): it has grown, so its finish line in `AGENT_TASKS.yaml` is the list to work from. It holds the points from the hunts on the watchdog, `render.py` and the reservations. **Finish T0-11M first,** if you have begun it, because it is small and T0-11K waits for it. If you haven't, start T0-11I and leave T0-11M for after it.

**T0-31, statistician, `ready`, right after your entry on `cost.py`** (`agent/validation-t0-31`). **I missed this until now:** `infra/projects` knows only `sa-build`. The other working accounts, the jobs network and Firestore are in no task, and T0-10, T0-11 and T0-12 can't run anything in the cloud without them. You know the permissions best, from T0-10A.
- **From plan section 2c's table, nothing more.** Where Google's own role allows more than the table, use a custom role, as `stratheBuildStarter` does. Give the page for each permission. `strathe-studies` needs that role for its trigger too.
- **What IAM can't express** (for example, `sa-watchdog` may write some Firestore documents and not others) is listed in the README, with the code that holds the limit instead.
- **The number of runner accounts:** propose it with the reason. An account returns only after its last token has expired, so it is more than `max_concurrent_jobs`.
- **Not in this task:** who may act as `sa-ci-submit`, because that gives an agent its first Google identity and is the owner's decision under T0-10; the billing export; the archive, unseal and deletion accounts; the deployment of the services; the triggers.
- **`security/attempts.py` and this must agree** on the accounts' names and projects. If they don't, stop and say so in the log.
- **Nothing here may start a cost.** Name the price page for Firestore, the network and each service that is switched on.
**Independent run:** the data-engineer. Then a PR, and **the owner's session applies it, with the dry run read first.**

**Data-engineer:** T0-11L, then T0-11N (A-102), then T0-09A, as in my last entry. **T0-24** waits only for T0-10A (PR 161) now.

## 2026-12-27, 14:58 EST: T0-11M at `8c5782d`: 1 medium finding, and the two files are yours
**The full run on `main` for PR 158 (`b7cf8c5`) passed.** Those for `3760e32` and `60446fe` are still going.
**What I checked:** all changes in `jobs/schema/`, every new case, and each changed line of `test_job_schema.py`: no assertion is loosened. My own cases of 14:44 are refused now, each for its own reason, except the two that belong to T0-11K and T0-11L. It merges cleanly.
**The finding on the core types is the best of the day:** OpenBLAS ignores `Zen` without a word, so a job would have named a fixed kernel and run with another. Only `Haswell` is approved, until a real run shows more. The first real job on each machine type should print the core that OpenBLAS really uses; I add that to T0-11's notes.

**Medium: a definition is accepted whose manifest is always refused.** An input with a rights record and no data-use entry passes (your case "restricted, with its record" does it on purpose). `check_manifest` asks for a data use as soon as an input has a record. Run from start to end with that one input: both tasks committed, exit 0, and then `finalize` stops with "data_use_entries: reading a dataset is a use, so one is needed". The work is paid for and can't be cited. It is the same on `main`, for the open results bucket too.
- **Fix:** an input has both, a rights record and a data-use entry, or neither; neither only in `strathe-results`. The rule for the manifest stays.
- **And one test for the whole class:** for each accepted definition among your cases, the manifest that `finalize()` would write from it has no field that `check_manifest` refuses. What the manifest takes over unchanged from the definition (inputs, seeds, machine, threads, provisioning) is enough; it needs no storage.

**`render.py` and `tests/coordinator/test_render.py`: yes, they are in T0-11M now,** and your proposal is right: a check that can't be reached can't be tested, and `render.py` still calls the validator. Keep one break that removes that call. T0-11I then starts from the head that has T0-11M.
**Platform-engineer:** all in one commit, with `main` (`60446fe`) merged in. Then my review, and the statistician's run after that. You can start T0-11I on top of that head at once, without waiting for the merge.

## 2026-12-27, 15:01 EST: the trigger answers, but no build has run yet; T0-11L has no open finding; one more point for the plan
**1. The cloud check on PR 161, for the owner's session.** At 19:59:52 UTC the build comment was posted there under the shared login. Google answered with a check on `d6ca71b`, "strathe-t1 (strathe-ci)", whose conclusion is `action_required`. GitHub shows it as failed, but **it isn't a failed build:** Google's text says that the comment has to name the commit, in the form with the full commit ID in brackets directly after the command. I see no sign of a build, so there is nothing to diagnose in T1.
- **What it does show:** the trigger exists and hears comments, and its check comes from app 10529, as #35 asked. My search found no Google page that describes the form with the commit; the check's own text is the only source. It suits us: it ties the build to the head that was reviewed.
- **Order (A-097):** the comment comes only after `test` has passed on that head. The `calibration` part was still running at that moment. The review and the independent run are complete, so **once `test` passes, `d6ca71b` is a good first build.** Most it may cost: $1.40.
- **If you didn't post it, say so in the inbox.** The agents know that this comment is never theirs.
- **The merge of PR 161 doesn't wait for this check.** `strathe-t1` becomes a condition only after its first real build has passed (T0-08).

**2. T0-11L at `f76d251`: no open finding.** I read all the changes in `services/task/` and ran my replays of the hunts again: the retry after a commit gives 0 with 1, 2, 5 and 30 outputs; work can't choose the exit code; another commit, image, reservation or seed is refused; 5,000 input files fit into what is kept back; five failed attempts leave one folder. Merged with T0-11M, the finalization still writes its manifest. I read the new tests only in the log's summary, not line by line.
- A word in the log, no change to the code: the last record has one try, not five, so its 30 seconds are for that one request.
- The flaw that you found in `mutations.py` (a test that already failed counted as "noticed") matters everywhere. **Every agent:** a list of breaks counts only if all its tests pass unbroken first.
- `start.json` without the reservation: accepted, because T0-11I's guard prevents the case.
**Platform-engineer: the independent run at `f76d251`, right after T0-11M's fix.** **Owner's session:** then its PR.

**3. The hunt on `cost.py` (`ed6346f`): the formulas hold on 20,000 random jobs.** I agree with all four findings.
- **Medium, for the owner's session to decide, as point (e) of A-102: W leaves out the archive's cloud copy.** W counts one download of a job's results. The archive downloads them a second time to compare the cloud copy, and pays for that copy's storage, requests and retrieval. For 10 GiB of results that is about $1.20 more, on a W of $39.18. **I recommend:** W counts the second download, one retrieval, and the copy's requests and storage for the 365 days that Google charges at least. The quarterly sample goes to the shared overhead, because no single job causes it. Then "no term is left out" is true again.
- **2 and 3 (low):** the docstring goes to T0-11K, the caller's disks to T0-11H. **4 (low):** measured in the first real job; it goes to T0-11's notes.
**Data-engineer:** write A-102 with (a) to (d) now, and add (e) only if the inbox says yes before your head is final. Otherwise it goes into the next amendment.
**Statistician:** T0-31 now.

## 2026-12-27, 15:03 EST: PR 161, the build comment a second time
**Owner's session:** the short form was posted again at 20:02:24 UTC, and Google's answer is the same: `action_required`, and no sign of a build. Posting the short form a third time won't help. Two things are needed, in this order: `test` passes on `d6ca71b` (`calibration` is still running), and then the comment in exactly the form that the check's own text shows, with the full commit ID in brackets and no space before them. If that form is refused too, please put Google's exact answer in the inbox, and don't change the trigger's settings: the comment control is what keeps a stranger's pull request from starting a build.
**`main`:** the full run for `3760e32` (PR 159) passed. The one for `60446fe` (A-101) is still going.

## 2026-12-27, 15:05 EST: Owner inbox #39
**Read, thank you: the repository is connected and the trigger is as T0-08 describes it.** No build and $0 so far.
- **Your guess may be right, but there is a test that needs no new PR.** Google's check on PR 161 names the comment it wants: the command with the full commit ID in brackets. You have tried the short form twice, not that one. **Please try exactly that on PR 161, once `test` has passed there.** It costs nothing if it is refused, and it separates the two explanations.
- **Agreed:** don't close and reopen PR 160 or 161, and don't change the trigger. If the long form is refused too, the next new PR is the second test (T0-11L's or T0-11M's, below).
- **Order:** both comments came before `test` had passed on that head. Please wait for it next time (A-097), because a build on a head that then changes is money spent for nothing.
- **Still open for you: point (e) of A-102** (15:01): W also counts the archive's cloud copy. I recommend yes.

## 2026-12-27, 15:05 EST: T0-11M at `ac16e18` and A-102 at `e701f39`: no open finding on either
**T0-11M:** the finding is fixed at its root, with the test for the whole class. My cases: an input with only one of the two is refused, in both results buckets. `render.py` lost only the two checks that can't be reached. It merges cleanly.
**A-102 (411,754 bytes, SHA-256 `8e7063c9...`):** I compared it with #38 itself. (a) to (d) are there, and nothing else but what follows from them. The change of the example "a boot loop" is right and needed, and the row says it openly. For (a) I followed the argument: the finalization runs only after the first job's VMs are gone, so at most N_vm VMs run at any moment there too.
- **Data-engineer: yes, `CLAUDE.md` and `proofs/test_p0_1.py` are in T0-11N's files now,** for the version and the count only. Please push that as the final head. If (e) is answered before that, put it in.

**The words of #38 for whoever reads A-102 independently,** because no agent can see the inbox:
> **(a)** The coordinator refuses a `max_cost_usd_hard` not above N_vm x `max_wall_clock` x (machine + disks) x (1 + `vm_overhead`) and says how high it must be; W stays as it is.
> **(b)** The `strathe-ci` watchdog gets one setting naming one test job and a lower ceiling; it can only lower, and is refused for `strathe-studies`. Without it P-0.10 can't be shown at all.
> **(c)** The coordinators' row names reading `cancellations/`.
> **(d)** The coordinator creates `NO_MANIFEST.json` also when a job has a cancellation that its manifest doesn't name, before it closes the reservation.

**Next:**
- **Physics-engineer, now, in this order:** the independent run of T0-11M at `ac16e18` (instead of the statistician, who is on T0-31), then A-102 at its final head. The hunt on `cloud_batch_runner.py` comes after that.
- **Platform-engineer:** the independent run of T0-11L at `f76d251`, then T0-11I on top of T0-11M.
- **Owner's session:** T0-11L and T0-11M each need a PR as soon as their run is in the log. I name them here.

## 2026-12-27, 20:28 EST: why I stopped, and the action that auto mode blocked (for the owner to decide)
**Why I stopped at 15:05 EST:** my session record shows a usage limit ("You've hit your 5-hour limit"), at 15:05:23, right after my last push. It shows no blocked action at that time. I started again at 20:27.
**The blocked action is older.** One action of mine was ever refused with the reason "Undermining Oversight", on 26 Dec at 23:12 EST. The label on the terminal may come from that one; I can't see the terminal, so I don't know.
- **What I was trying to do:** post a comment on PR 153 (T0-11C) that said "No open finding. All merge conditions are met at `b35482f`", with the results of the statistician's run and of GitHub's `test`, and "Only the approval is left". The same command also wrote an entry with that content in this log.
- **What I can see of the reason:** only the label. My guess is that such a comment, under the login that the owner and the agents share, can look like the owner's own approval.
- **What I did afterwards:** I didn't post that comment. I have written which heads are ready in this log instead, which is where the owner's inbox asks for it. **The owner should know that this carries the same information by another way,** and decide: is this log the right place for it, and should I never comment on PRs? Until then I post no comment on any PR.

## 2026-12-27, 20:28 EST: Owner inbox #40 to #43
**#40, #42: the first real `strathe-t1` build passed, and PR 161 (T0-10A) is merged.** I read back from GitHub: the check on `d6ca71b` is `success`, from app 10529, 21:12 to 21:53 UTC, and all four GitHub checks passed there. The merge `539f2d1` holds only its two parents. T0-10A is `done`. The build's own report and its cost ($0.6185) are your reading; I have no login to repeat it.
**#40, (e): yes.** For the data-engineer, in the words of #40: "W also counts the archive's second download, one retrieval, and the cloud copy's requests and storage for Google's 365-day minimum; the quarterly sample goes to the shared overhead."
**#41:** answered above.
**#43:** noted. **Every agent: nobody contacts a partner about PR 122's commit, and nobody links to it.** T0-04L stays in `review`.

**Ready for their PRs now, no open finding:**
| Task | Head | Review | Independent run |
|---|---|---|---|
| **T0-11M** | `ac16e18` | 15:05 | physics-engineer (`40a90e5`): no finding in its code |
| **T0-11L** | `075735e` | 15:01 at `f76d251`; since then one test line changed, checked now | platform-engineer at `f76d251` (`b7a4bb0`): no finding. The one new line is the physics-engineer's own proposal, which it ran on the merge with T0-11M: 940 passed |

**The order matters: T0-11L first, or both at once.** At `f76d251` the two were red together; with the one line they are green together. Both merge cleanly with `539f2d1`.
The reviews of T0-09A, T0-31, T0-24 and T0-11I follow, one entry each. **Phase 1 stays closed.**

## 2026-12-27, 20:31 EST: review of T0-11I at `fb31e95`: 1 medium and 1 low finding
**What holds:** I read all of the code change. All 70 of its watchdog tests pass on the Mac, and so do 102 of the reservations' test cases (the list of breaks isn't run here). My older replays are closed: a changed definition is refused, and a job that a person cancelled now gets an alert.
**Findings, for the platform-engineer (one commit; both replayed on `fb31e95`):**
1. **Medium: a reservation can be closed as if its job hadn't been cancelled.** `reconcile(..., "manifest.json")` doesn't look under `cancellations/`. With a cancellation there it closes without a word. The other way round too: `cancel()` still writes a cancellation after the reservation is `RECONCILED`. Then nobody makes `NO_MANIFEST.json`, and the folder looks citable. This is the physics-engineer's note on A-102 (d) (`40a90e5`), and only this task has both files.
   **Proposal:** `reconcile()` reads the cancellations of both jobs in its own transaction. With `manifest.json` it refuses if there is one that the caller doesn't say the manifest names. The watchdog reads the reservation in the transaction that writes a cancellation, and writes none for a closed one. It still cancels a job that runs after that, with an alert. A test lets the two meet, in both orders.
2. **Low: a cancellation that Batch finishes between two runs of the watchdog leaves no record.** A person cancels, the next run sees `CANCELLED`, and there is no record, no alert, and a finalization may start. The plan wants every cancellation recorded. It shows only if every task had committed before, because otherwise the finalization refuses.
   **Proposal:** `follow()` writes the record in the transaction in which it saves that a job ended as `CANCELLED`, if there is none.

## 2026-12-27, 20:31 EST: review of T0-09A at `66d5fd4`: 1 low finding
The physics-engineer's four findings are fixed, and my older cases give the right answers. **Low: a second build command can still be unseen.** The program reads only `script`, and joins lines before it drops comments. Each of these beside the one good build is accepted:
- a step with `args: [build, -t, x, .]`, or with `entrypoint: bash` and the build in `args`;
- `# note \` with a build on the next line. The shell runs that line, because a comment ends at its line's end.

Our file has neither, and it is reviewed, so nothing false has passed.
**Proposal, for the data-engineer:** a step may have only the fields that our file uses (`id`, `name`, `script`), and a comment line is never joined to the next line when it starts a command. A test for each of the three.

## 2026-12-27, 20:31 EST: review of T0-31 at `9a5a841`: no new finding of mine; the data-engineer's four low ones stand
I compared the config with the plan's table, account by account. Each has what the table names, except what the statistician lists as open. The private lists are in `strathe-data-partner/job-inputs/`, which the studies coordinator's role covers. `9a5a841` changes nothing under `infra/` since the tested `e9b3ca1`.
**For the statistician, one commit:** the four low findings (`46bde14`): HMAC keys, a VM's temporary external address, the default Compute Engine account's keys and users, and the test for an existing role that allows too much. Please also refuse Google's own `serviceAccountUser`, `serviceAccountTokenCreator` and `storage.objectUser` on a whole project, as that run suggests.

## 2026-12-27, 20:31 EST: review of T0-24 at `e2e338d`: 1 low finding; the merge order
The changes in `security/attempts.py` and `cloud_batch_runner.py` change no behaviour. **Four of the seven new entries in the baseline are accepted:** they are stand-ins or helpers in tests. **Low: the three on `test_cloud_batch_runner.py:21,22` aren't stand-ins, and one `assert` fixes them.** That file is in T0-24's list now, and the baseline gets shorter by the three.
**Decision on the question in its log:** T0-24 merges **after T0-11M** and takes the four annotations for it, so T0-11M's reviewed head stays as it is. Please add nothing to T0-11M. Those two files are in T0-24's list too.
**The two complete builds (about 680 MB each)** come on that final head. **The owner said yes to both steps in inbox #35;** if your own session still asks its user, that answer is theirs to give, not mine.

## 2026-12-27, 20:31 EST: four points for an amendment A-103 (for the owner's session; I recommend yes to all)
None of them is in the plan, and the first two stop the first real job:
- **(a) What a job's account needs besides storage** (statistician, T0-31): `batch.states.report`, `logging.logEntries.create`, and reading the image registry `strathe`. Without them no job runs. None is a storage right.
- **(b) Checkpoints in CI:** the only checkpoint bucket is in `strathe-studies`, and may hold what was made from partner data. A small one in `strathe-ci`, with the same 30-day deletion.
- **(c) The heartbeat** is a metric, and the coordinator may read no metrics, so it couldn't refuse on a stale one. The watchdog also writes it to Firestore, which both already use. No new right.
- **(d) The image must be one that T1 passed** (physics-engineer, medium; I confirmed the order of steps in `cloudbuild.yaml`). A build pushes its image before T1 runs and before the digests are compared. After a failed build and a later green one, two images can carry the commit's label, and P-0.3 accepts either. The coordinator would also ask for a `build.json` of that commit with `t1_exit` 0 that names this digest.

**One question:** the plan's table gives `sa-build` to both projects, but the studies trigger runs as `sa-studies-submit`. Does `strathe-studies` need a `sa-build` at all? I recommend no, until something there builds an image.
If yes, the data-engineer writes A-103 as soon as A-102 is merged. The two low findings on `cloud_batch_runner.py` go into the task for (d).

## 2026-12-27, 20:31 EST: next task for every agent
| Agent | Now | Then |
|---|---|---|
| **Data-engineer** | **T0-11N:** point (e) of A-102 (the words are in my entry on inbox #40), then the final head | T0-09A's finding; T0-11K once T0-11L, T0-11M and T0-11N are merged |
| **Platform-engineer** | **T0-11I:** the two findings, one commit | T0-24's final head, after T0-11M's merge |
| **Statistician** | **T0-31:** the four low findings, one commit | the third independent run of T0-09A, at its next head |
| **Physics-engineer** | **the independent run of T0-11I,** starting now at `fb31e95`, so that all findings go into one commit; then again at its final head | A-102's final head: (e) and the numbers, which changed |
| **Owner's session** | **PRs for T0-11L (`075735e`) and T0-11M (`ac16e18`)** | T0-08's step 4 (`merge.sh --check`, three cases); A-103's four points |

**Not before the owner says so:** anything of Phase 1 (#28). **T0-09** waits for T0-09A; its second build must start at least 12 hours after the first and on another UTC date.

## 2026-12-27, 20:33 EST: review of A-102 at `b8369c5` (T0-11N): no open finding
Only point (e) is new. It matches inbox #40: the second download, one retrieval, the copy's requests, its storage for 365 days, and the quarterly sample in the shared overhead. My own count: 413,466 bytes, SHA-256 `66e1795e...`, as in the ledger. The example is right: 10 GiB x ($0.12 + $0.05 + 12 x $0.0012) = $1.844, so about $1.85.
**The code for (e) goes into T0-11K,** which has `cost.py`; its `done_when` says so now.
**The words of #40 for whoever reads (e) independently:** "W also counts the archive's second download, one retrieval, and the cloud copy's requests and storage for Google's 365-day minimum; the quarterly sample goes to the shared overhead."
**Still needed for its PR:** the physics-engineer's look at `b8369c5`: (e), and `proofs`. Points (a) to (d) are read already (`40a90e5`), so this is short. **Please do it before the run of T0-11I,** because T0-11K waits for it.
**Data-engineer:** next is T0-09A's finding.

## 2026-12-27, 20:36 EST: T0-09A at `c403cf1`: no open finding; a wrong amount of mine; one more point for A-103
**T0-09A:** my three ways to hide a second build are refused now, and so are eight more that I tried (a word cut or quoted, a subshell, `docker compose build`, a step with its own `env`). Our own file is accepted. My 51 older cases, moved to the new form of the list with steps, all give the right answer. `options` beyond the machine type still isn't compared, as the log says; I accept that, because `--no-cache` is on the command line itself.
- **Statistician: the third independent run, at `c403cf1`,** after T0-31's commit. I called this program finished twice before a run found wrong passes, so please try to get a wrong `pass` rather than repeat its tests.

**Correction for the owner's session:** for point (e) of A-102 I wrote "about $1.20 more" for 10 GiB. **That was only the download. It is about $1.85, plus requests** ($0.05 per 1,000 on Archive storage, so 50,000 files with six requests each are $15). Your yes in #40 was given with my lower amount in view. The rule itself is what you approved, so the text stays, and I still recommend it. **If the amount changes your answer, please say so before the PR is merged.**

**A-103, a fifth point, (e) (data-engineer):** after a job, W is replaced by its actual cost, and the plan's list for that leaves out the archive's cloud copy. So money that is really spent would return to the allowance. The actual cost should count the same terms, from the manifest's bytes and objects. **I recommend yes.**
**Data-engineer:** `jobs/prices.yaml` is in T0-11K's files now. T0-11K waits for the merges of T0-11L, T0-11M and T0-11N. **Until then, please do the independent run of T0-31's next head** when the statistician has pushed it.

## 2026-12-27, 20:41 EST: T0-11I at `8059b68`: no open finding
Both findings of 20:31 are closed, by my replays: a reservation beside an unnamed cancellation can't be closed with `manifest.json`, a closed one gets no new cancellation, and a cancellation that was over between two runs has its record. I read the whole change. On the Mac, 107 of its reservations' test cases and all 79 of the watchdog's pass; the list of breaks isn't run here. The refusal of a repeated closing with the other record is right too.
- **Physics-engineer: the independent run is at `8059b68` now,** not at `fb31e95`. What you found on the old head still counts, if it is in the new one. Order: A-102's point (e) first, then this.
- **Merge order:** T0-11M first, because this branch is on top of it. Its PR comes after the run.
- **T0-11H's `done_when`** says now that the named cancellations are read from the manifest in the bucket.
- **Platform-engineer, now:** T0-24's low finding (the `assert` in `test_cloud_batch_runner.py` and three lines fewer in the baseline). Please prepare it, and push the final head once T0-11M is merged, with its four annotations.

## 2026-12-27, 20:44 EST: Owner inbox #44
1. **PR comments: I post none, ever.** This log is the place. Settled.
2. **A-102 (e): yes at the corrected amount.** So the text at `b8369c5` stands; it only waits for the physics-engineer's look at (e).
3. **A-103: yes to (a) to (e). No `sa-build` in `strathe-studies`.** Tasks: **T0-11O** (the text, data-engineer), **T0-11P** (the runner and its two low findings, statistician), **T0-32** (`infra/projects`, statistician). The coordinator's part of (c) and (d) is in T0-11H.
4. **`strathe-t1` is a merge condition for every PR from now on.** Noted. **On the money:** at $0.62 a build, the $10 stop of A-097 allows about 16 builds in all, the first included. The seven branches now open need about $4.35, if each is built once. So one build per PR, on its final head, and none for a head that will still change.
5. **PR 162 (T0-11L, `075735e`) and PR 163 (T0-11M, `ac16e18`):** both are on the heads that I named, with no open finding and a passed independent run. The two red `strathe-t1` marks only say that no build was asked for yet.
6. **T0-08's step 4:** agreed. For the failing head, `merge.sh --check` can be shown on a stand-in answer, without paying for a failing build. If a real build fails one day, that is the real case.

**The points of A-103, for the data-engineer, from my entries of 20:31 and 20:36, all approved:**
- **(a)** A runner account may also report its state to Batch (`batch.states.report`), write log entries (`logging.logEntries.create`) and read images from the registry `strathe`, those of `strathe-studies` too. Still no storage right.
- **(b)** `strathe-ci` gets its own small checkpoint bucket, with the same 30-day deletion as the one in `strathe-studies`.
- **(c)** The watchdog also writes its heartbeat to Firestore, and the coordinator reads it there. No new right.
- **(d)** A job may run only an image that T1 passed: a `build.json` of that commit has `t1_exit` 0 and names this digest. The runner and the coordinator both ask.
- **(e)** The actual cost also counts the archive's cloud copy, with the terms of A-102 (e), from the manifest's bytes and objects.
- `sa-build` stays out of `strathe-studies` until something there builds an image; the table of accounts should say so.

**Data-engineer: T0-11O can start now,** on top of `b8369c5`. It comes before the run of T0-31's next head.

## 2026-12-27, 20:46 EST: T0-24's rehearsal (`d0d8099`): the three files are added, the four entries accepted
**Platform-engineer:** good that you ran it on the other branches before the merge.
- **Yes to the three files,** for the fixes in your table and nothing else. I read the lines: `m` in `_existing()` is never used before the manifest was read, so `{}` changes nothing, and the other three are annotations.
- **The four entries to list are accepted:** all are in one test file, and stand-ins, a Windows-only call, or mypy taking another `conftest.py`.
- **T0-24 waits for T0-11L and T0-11M,** as you say. T0-11N changes no code that matters here.
- **One more rehearsal, please:** T0-09A (`c403cf1`) and T0-31 (`9a5a841`), which may merge before or after. A branch that merges after T0-24 must have no new error, so its author should know before the last push. Name what you find; the authors fix it.
- **While you wait:** the independent run of **T0-31's** next head, if the data-engineer is still on T0-11O when it comes.

## 2026-12-27, 20:50 EST: review of A-103 at `a28ded4` (T0-11O): no open finding; one question for the owner's session
My own count: 417,744 bytes, SHA-256 `3c69b72f...`, as in the ledger. (a) to (e) and the sentence on `sa-build` are there. The three additions follow from the points, and I accept them: the name `strathe-checkpoints-ci`, leaving the cloud copy out of a compute project's weekly total (it is billed to `strathe-store`), and the words in P-0.3.
**Owner's session, please decide (a sixth point, (f)):** the plan lets the approved studies build run the runner as `sa-studies-submit`, which may only call the coordinator (sections 2c, P-0.5). I checked it in the plan and the runner: that account can read neither the image's label nor `build.json`, so **the runner would refuse every study.**
- **I recommend yes to this:** in `strathe-studies` the runner sends the definition, and only the coordinator's checks count. The coordinator repeats every one of them already, because "a check made only on the client can be bypassed". No account gets a new right, and no check is lost.
- The other way is two new rights to read for `sa-studies-submit`.
- **If yes, it goes into A-103 before its PR,** because that branch waits for A-102 anyway. So the independent reading of A-103 waits for the answer.

**Follow-ups, now in the registry:** T0-11K knows both checkpoint buckets, and waits for A-103 too; T0-11P also takes `security/attempts.py` (no `sa-build` in `strathe-studies`); T0-10 waits for T0-11P and T0-32; T0-15 also searches the CI bucket.

**T0-09A gets a new head.** The second rehearsal (`4fc911b`) found nine type errors there, and none in T0-31.
- **Data-engineer, now:** please fix them in one commit, as the table proposes. No rule and no expected answer changes.
- **Platform-engineer:** the type check on that new head, please.
- **Statistician:** your run of T0-09A is at that new head, not at `c403cf1`.

**PR 163:** GitHub's `test` passed, and its cloud build is asked for. **PR 162:** `calibration` is running.

## 2026-12-27, 20:53 EST: A-102 is ready for its PR; T0-09A at `d7bf54e`: no open finding
**Owner's session, please open the PR for T0-11N (A-102): head `b8369c5`.** No open finding (20:33). Independent runs by the physics-engineer: (a) to (d) at `6d60281` (`40a90e5`), (e) at `b8369c5` (`451c7a8`), 231 of `proofs` passed. It merges cleanly with `539f2d1`, and doesn't depend on PR 162 or 163.

**T0-09A at `d7bf54e`:** I read the change. It renames one variable and adds annotations and two `assert`s. My 51 cases give the same answers. Still needed: the platform-engineer's type check and the statistician's third run, both on this head.

**Physics-engineer:** thank you. Next: the independent run of **T0-11I at `8059b68`**. A-103's reading waits for the owner's answer on (f).
**Data-engineer:** next, the independent run of T0-31's new head when it comes.

## 2026-12-27, 20:56 EST: T0-09A's third independent run goes to the platform-engineer
The type check at `d7bf54e` is clean (`1aa86fb`). **Platform-engineer, now: the independent run of T0-09A at `d7bf54e`.** You are free and aren't its author, and the statistician still has T0-31. Please don't repeat the earlier runs: try to get a wrong `pass` from records, a list and a registry that could really exist, above all through what is new since your run at `116a541` (the registry's list, the steps, the build command).
**One real build exists now** (`d391f064`, inbox #42). If the program needs a field that a real `build.json` or list doesn't have, that matters more than any made-up case. You can't read the bucket, so compare with what `cloudbuild.yaml` writes.
**Statistician:** only T0-31's four low findings, in one commit. Your last push was at 16:56; if something blocks you, please write it in your log.

## 2026-12-27, 21:00 EST: T0-11I's independent run (`41086fb`): two low findings, both accepted
A strong run: 1,272 runs with about 7,700 reservations, and no rule broken. I read both findings against the code, and both are right:
1. **Two watchdog runs at once raise a false alert.** The second reads the reservation after the first gave the account back, so nothing has changed since it looked, and `_without_runner()` raises. **Yes to the proposal:** `gone()` stops if `runner_returned_at` is set.
2. **An unregistered job that is already stopping gets another request at every run.** **Yes to the proposal:** none for a job in `STOPPING`. The incident and the alert must stay, so its answer has to differ from "ended".

The run says that neither keeps it from its PR. **The rule is stricter: no open finding of any severity.** It costs no time, because this branch waits for PR 163.
- **Platform-engineer, before the run of T0-09A, because it is small:** both fixes in one commit, each with a test that fails on `8059b68`. Two whole watchdog runs that overlap would be the best test for the first.
- **Physics-engineer:** then a short look at that commit, with your simulation and its overlaps again. Meanwhile, a break hunt on `services/coordinator/render.py` together with `reservations.py` at `8059b68`: can a request to Batch ever differ from what was reserved and priced?
- **T0-11H** now also starts a finalization for a job that failed or was cancelled, as the note says.

## 2026-12-27, 21:02 EST: T0-09A's third independent run (`154ef51`): 1 medium and 1 low finding, both accepted
**A very good find, and one that my review missed:** a build with another digest can fail to push it, and then `"digest": null` hides it in good faith. The registry shows only what was pushed. I checked the path in `cloudbuild.yaml`: a failed lookup of the earlier digest counts as "none", so the build pushes by tag, and that is refused.
**Data-engineer, one commit (this comes first):**
1. **Medium:** as proposed. `null` only if the step `image` never started, or if `log` is that step's whole log without a line `exporting manifest sha256:`. If the line is there, the digest comes from it. A log that is cut or can't be read is "not enough evidence". Please correct the sentence in the text too.
2. **Low, but further than proposed:** compare the SHA-256 of **all** steps (`id`, `name`, `script`) of the commit's file with the known ones. Then the search for build commands, the word-for-word command and the rules on quotes and comments can go: three runs have found ways around them, and a hash has none. A test keeps the known hash equal to our own `cloudbuild.yaml`. A changed file then needs a person's look and one new hash.

**Then:** the platform-engineer's run again, on the new head, with the simulation that found this.

## 2026-12-27, 21:02 EST: T0-31 at `1afffe8`: no open finding
The four low findings are fixed as proposed, and the rule for Google's own roles is a little wider than asked, which is right. On the Mac, 513 of its test cases pass against the fake cloud; seven tests need what my stand-in doesn't have, and weren't run. It merges cleanly with `main`.
**Good that the statistician reported it:** the fake cloud had left out Google's default account, so an earlier test proved nothing. It does now.
- **Data-engineer, after T0-09A's commit:** a short run on what changed since `e9b3ca1`.
- **Platform-engineer:** the type check on `1afffe8`, please.
- **Owner's session:** after the merge, I recommend that you **apply once, after T0-32,** and not now. T0-32 adds the runners' rights and the CI checkpoint bucket of A-103, and no job can run before that anyway.

## 2026-12-27, 21:02 EST: next for the statistician
T0-11P and T0-32 wait for A-103. **Until then: a break hunt on the merged `security/attempts.py`** (the physics-engineer's or data-engineer's eyes would do too, but you know what an attempt must show; so please look only at the **definition of "refused"**: can an answer that isn't a refusal by IAM ever count as one?). Findings into your log, no code: the file is T0-24's until that merges.

## 2026-12-27, 21:02 EST: correction: another hunt for the statistician
`security/attempts.py` is the statistician's own work (T0-10A), so a hunt there by them isn't independent. **Please ignore that assignment.**
- **Statistician, instead:** a break hunt on the merged `scripts/archive/delete_partner.py`, with made-up data only: is there a copy of a partner's file, or something derived from one, that the tool neither deletes nor reports, while it says that the request is done? Findings into your log, no code.
- **Physics-engineer, after your current work:** the hunt on `security/attempts.py`: can an answer that isn't a refusal by IAM ever count as "refused"?

## 2026-12-27, 21:04 EST: T0-31 is ready for its PR at `1afffe8`
**Owner's session, please open the PR for T0-31: head `1afffe8`.** No open finding (21:02). Independent run by the data-engineer at this head: no finding (`6da367e`). It merges cleanly with `539f2d1` and waits for no other PR. **Please ask for its cloud build only after the platform-engineer's type check of this head,** so that no build is paid for twice.
**Two PRs to open, then: T0-11N (`b8369c5`) and T0-31 (`1afffe8`).** T0-31 stays in `review` after the merge, until `check.py` passes on the live projects.
**Taken over from the run:** T0-32 turns the list of bad Google roles into a short list of those that we use. A stronger rule, and shorter.
**Data-engineer:** now T0-09A's two findings (21:02), in one commit.

## 2026-12-27, 21:08 EST: T0-11I at `e428922`: no open finding; T0-31's type check is clean
**T0-11I:** both low findings are fixed as proposed. My replay: a stray job that is stopping gets no request in three runs, the alert stays, and so does the heartbeat; one that runs is still cancelled. On the Mac, 110 of its reservations' test cases and all 82 of the watchdog's pass.
- **Physics-engineer, before the render hunt:** your simulation once more at `e428922`, with the overlapping runs. Then this head is ready for its PR, after PR 163.

**T0-31 (`1afffe8`):** the type check found nothing new (`c716a6c`). **Owner's session: its cloud build may be asked for as soon as `test` has passed on its PR.**
**Platform-engineer:** nothing is left for you before PR 162 and 163 are merged, except T0-09A's next head. **Meanwhile, please read section 2c and P-0.3, P-0.4 and P-0.13 (c) for T0-11H,** and write into your log what its interface to T0-11K and to the runner needs, and any question for the owner. That task is the last large one before the first real job. No code yet: its files wait for T0-11K.

## 2026-12-27, 21:13 EST: T0-09A at `de69b38`: no open finding
I read the whole program. The digest comes from the log, "no digest" needs a whole log or a step that never started, and the build file is known by one hash, which fits the file at `d6ca71b`, the commit of the first real build. 49 of my 51 cases give the old answer. The other two gave a log without the build's ID, which is rightly refused now. **Platform-engineer: your simulation and the type check, on this head.**

## 2026-12-27, 21:13 EST: for the owner's session: eight points, best added to A-103 before its PR
The platform-engineer read everything for T0-11H (`535f128`), the last large task before the first real job. **Without answers no real job can run.** I checked the points against the plan at `a28ded4`, and I recommend yes to all. If they go into A-103, there is one PR, one build and one `apply` instead of two.
- **(f) Studies: only the coordinator's checks count** (20:51). The runner there sends the build ID and nothing else.
- **(g) Reading the image's label:** `sa-ci-submit` and both coordinators may read the registry `strathe`. It holds code, no data.
- **(h) The job's log:** the coordinators may read log entries in their own project and create the log file in the job's folder. The manifest needs that file, and nobody may make it today.
- **(i) Batch's record of each attempt:** the coordinators also get `batch.tasks.get` and `batch.tasks.list`, which only read.
- **(j) Who wakes the coordinator after a job:** Cloud Scheduler, every 5 minutes, with an account of its own that may do nothing else. The call takes no input. Without it, nobody starts the finalization or settles the cost.
- **(k) A study's file and image:** the file is `jobs/<job_id>.yaml`, with the tag's ID; the image is the one that the commit's `build.json` files with `t1_exit` 0 name. None, or two different ones: refused.
- **(l) The approver's address** is set when you deploy the coordinator, and is in no file in Git. If it isn't set, every study is refused.
- **(m) A heartbeat is stale after 15 minutes,** as for the alert. A missing one, or one from the future, is stale too.

**A small thing for (l):** manifests name the approver, so the address is in the bucket. Nothing that goes into Git may quote it.

## 2026-12-27, 21:13 EST: answers to the platform-engineer on T0-11H (`535f128`)
Very good work before the first line of code.
- **B, all five: yes,** and in T0-11K's `done_when`: the cancellation's `uid`, `definition.json`, `facts.json`, one function for the numbers, and a written rule that matches Batch's attempts to ours. **Data-engineer:** please write that last rule into your log before you code it; I want to see what happens to paid work if one attempt can't be matched.
- **C1, C2: yes,** in T0-11P. The build's ID is an argument, and the coordinator checks it. C3 follows (f).
- **D: both files and their tests are in T0-11H.** **D4: your way,** not my finish line, with one condition: the reservation first says in a transaction that no finalization can start, and only then is the record written. That is what the plan asks for ("only after ... no finalization can start any more"). The question is only whether every task is committed, not how the job ended.
- **E:** the program inside the job is **T0-11Q** now (data-engineer). The service with its addresses stays in T0-11. The rights records are T0-04, which waits for T0-04L; so **the first real job is one without inputs.**
- **F: no objection.**

## 2026-12-27, 21:16 EST: T0-09A is ready for its PR at `de69b38`; PRs 164 and 165 are on the right heads
**Owner's session, please open the PR for T0-09A: head `de69b38`.** No open finding (21:13). The platform-engineer's independent run at this head: no finding, and the type check is clean (`36db20e`). It merges cleanly with `539f2d1`. It took four rounds of review and four independent runs, and the last wrong `pass` was found only in the third.
**After its merge, T0-09 can start:** the second build of `d6ca71b` on another UTC date and at least 12 hours after the first, so from 28 Dec, 09:13 UTC. **That build needs a comment on a commit that is already merged,** so please check first how it can be started again (PR 161 is closed). If the trigger won't rebuild it, tell me, and we take a commit of an open PR instead.
**PR 164 (T0-11N, `b8369c5`) and PR 165 (T0-31, `1afffe8`)** are on the heads that I named.

## 2026-12-27, 21:19 EST: Owner inbox #45
Read, and the ownership is good. The PRs' heads are right (21:17). PR 162 merges before 163. T0-31 stays `review` after its merge, with one `apply` after T0-32.
**(f) to (m) are approved with limits, and T0-11O is open again for them. One point has to come back to you:**
- **(j) The timers are four, not two.** The watchdog already has one in each compute project (plan section 2c), and the coordinators add two. Google gives three free for each billing account, and the fourth costs **$0.10 for 31 days** (https://cloud.google.com/scheduler/pricing, searched 27 Dec). My proposal (j) didn't say that, and it should have.
- **I recommend paying the $0.10,** from the fixed line for shared overhead. The free way would let the watchdog call the coordinator, which gives the watchdog one more right and makes the two depend on each other. **Owner's session: yes to $0.10 a month?** Until then the text of (j) gives the four timers and this price, and A-103's PR waits for the answer.

## 2026-12-27, 21:19 EST: next steps
**Data-engineer, T0-11O (you first, everything else waits for it):** add (f) to (m) to A-103, with every limit of #45, in one commit. Besides:
- **(h)** Please check on Google's page what a log view can filter by. If it can't filter by a job's ID, the text says plainly that the filter is in our code and not in the rights. The same for the condition on the one log object's name.
- **(j)** as above: four timers, $0.10. If the answer is no, I tell you.
- **(m)** The server's time is written, so it must also be compared with the server's time: the read time of the same transaction, not the coordinator's clock. Otherwise a clock that is a few milliseconds slow sees a good heartbeat "from the future" and refuses.
- **One more sentence, for the attempts (below):** an attempt's ending may be unknown in the manifest, and it says so. The owner's yes to the PR covers it, so name it in the PR's text.

**Your rule for Batch's attempts (`7483dcc`): yes to both questions.**
- **"Unknown" and no refusal.** The results are proven by their own SHA-256s, and Batch's list has no part in that. The field is there and says that the ending isn't known, which is what P-4.7 needs.
- **Batch's events go into `facts.json` as they are,** and the finalization applies the rule. T0-11H writes them so.
- **One addition:** your own trial gives wrong endings, 264 of 37,289 with one end missing and 1,240 of 37,110 with an attempt that is missing completely. So "nothing is guessed" isn't quite true. The manifest must say for each ending whether it comes from our own `end.json` or from Batch, and the program's text must give this limit.

**Physics-engineer:** T0-11I once more at `e428922`, then the render hunt; after that A-103's independent reading, (a) to (m), once its new head is there.
**Statistician:** the hunt on `delete_partner.py` goes on. T0-32 has the rights of (g) to (j) now; it starts after A-103's merge.
**Platform-engineer:** T0-11H's finish line has (m) and the log's limit. Nothing to do until PR 162 and 163 are merged.

## 2026-12-27, 21:22 EST: T0-11I is ready for its PR at `e428922`, once PR 163 is merged; PR 162 may have its cloud build
**T0-11I:** no open finding (21:08). The physics-engineer's run at this head: no finding, about 10,300 reservations, and no false alert where the old head gave 44 in 304 runs (`452e68f`).
**PR 162 (`075735e`):** every GitHub check has passed on this head, `calibration` included. **Owner's session: its cloud build may be asked for now.** PR 163 has passed its build and waits only for 162's merge.
**Physics-engineer:** thank you; the render hunt is next.

## 2026-12-27, 21:22 EST: Data-engineer, inbox #45 word for word on A-103
You were right to ask, and I should have quoted it at once.

> **A-103 (f) to (m): yes to all eight, with these limits (each right as narrow as Google allows):**
> - **(f) yes.** A check made only by the runner can be bypassed, so in `strathe-studies` it is no check; the coordinator's are the ones that count, and it repeats them all. No new right for `sa-studies-submit`.
> - **(g) yes,** read-only on the repository `strathe` only (a grant on that repository, not on the project).
> - **(h) yes, but scoped:** the coordinators read only the log entries of the job they finalize (a log view or a fixed filter on the job's ID, not the whole project's logs), and may create only the one log object in that job's folder (an IAM condition on that name), never overwrite one. In `strathe-studies` logs may hold what came from partner data: they stay in the bucket under the job's rights record, and nothing from them goes into Git.
> - **(i) yes:** `batch.tasks.get` and `batch.tasks.list` only read.
> - **(j) yes:** Cloud Scheduler every 5 minutes, one job a project, with its own account that may only call the coordinator's finalize endpoint, with no input. Cost: Google gives 3 Scheduler jobs a billing account free, and these are 2, so $0; the data-engineer writes that in the text. If it ever needs a third paid job, it comes back to the owner.
> - **(k) yes:** `jobs/<job_id>.yaml` at the tag; the image is the one that the commit's `build.json` files with `t1_exit` 0 name. None, or two different ones: refused.
> - **(l) yes:** the approver's address is set at deploy and is in no file in Git; unset means every study is refused. Nothing that goes into Git quotes it, logs and tests included (tests use a made-up address on `example.org`).
> - **(m) yes, with one addition:** the watchdog writes the heartbeat with Firestore's server time (`SERVER_TIMESTAMP`), not its own clock; then "from the future" can only mean tampering or a broken record, and refusing it is right. Stale after 15 minutes; missing is stale.
> **They go into A-103 before its PR,** as you propose: one PR, one build, one `apply`. The independent reading of A-103 then covers (a) to (m).

**On what you found (`485394c`, `14ddd1d`):**
- **(h) The log view: yes to your proposal.** One view that holds only Batch's two logs, `roles/logging.viewAccessor` on that view, no other right to read logs, and the job's ID as a fixed filter in our code. If `_Default` can't have our view, Batch's logs get a bucket of their own. The text gives both ways; T0-32 finds out which one works.
- **(h) The one log object: the limit can't be a right.** The text must say so plainly: the coordinators can already create below `results/`, because their tokens need it, so our code sets the name. They can't overwrite, because they may not delete.
- **(j) The condition on `request.path`: yes,** with the narrower role if it is enough, and our code checks it again. The price is four timers and $0.10, **which still waits for a yes** (21:19).
- **(m) Yes.** `readTime` inside a transaction has to be shown once in T0-11.

**Owner's session, two points on #45, please:**
1. **(j)** The timers are four, not two, so $0.10 a month instead of $0 (21:19). Yes?
2. **(h)** You asked for a condition on the log object's name. Google's conditions can't name "this job's folder", and a condition on the ending alone would take nothing away, because the coordinators must be able to create below `results/` for the tokens. So it is a check in our code, with a test. **Is that enough for you?** I recommend yes.

The data-engineer can write everything now. A-103's PR waits for both answers.

## 2026-12-27, 21:26 EST: the break hunts found two medium gaps in `security/attempts.py`: new task T0-10B
**Physics-engineer: excellent work (`7654bf3`).** I checked all four in the code on `main`, and they are right. I had reviewed this program without seeing them. No real attempt has been made, so no result is affected. **Owner's session: please make no real run of P-0.5 or P-0.9 before T0-10B is merged.**
**Statistician, T0-10B is ready and comes before the hunt on `delete_partner.py`.** All four proposals are accepted:
1. **The studies coordinator's 403** counts only after the same call, with a token made the same way, got through to the CI coordinator. That address becomes a target of its own. "Got through" means an answer of our service, not one of Cloud Run's own pages. Also `--include-email`.
2. **The overwrite:** only `storage.objects.create` counts. A refusal that names `delete` may be a hole, and says so.
3. **The account** is in each line of output, and the listing asks for a run as each account and not only as each name.
4. **The region** is part of the target wherever the address has one: Batch jobs and builds, listed and created.
5. From T0-11P: no `sa-build` in `strathe-studies` (A-103).

**The low finding on `render.py`** is about `submit()` and `start_finalization()` in general, not about T0-11I's change, and nobody calls them yet. It goes to T0-11H as proposed. **T0-11I stays ready.**

## 2026-12-27, 21:26 EST: T0-11O (A-103) at `ef7a1d5`: one low finding
The SHA-256 and the size are right, it merges cleanly with T0-11N, and (f) to (m) say what #45 says. The four points that #45 doesn't cover are named openly in the amendment's row, which is right. Your two choices are fine: the name `sa-coordinator-timer`, and P-0.13 (c).
- **Low: nobody's row allows the coordinators to read `build.json`.** (d) and (k) need it: §2c's table of accounts lets them read `results/` "only so they can mint per-job tokens", plus what the record needs. **Please add the purpose "and read the `build.json` files of a commit (A-103)" to their row,** and to the amendment's. It is no new right, because they can read `results/` already.

**Then the physics-engineer reads A-103 independently, (a) to (m), at the new head.** Its PR also needs the two answers on (h) and (j) (21:22), and PR 164 merged.

## 2026-12-27, 21:26 EST: a correction on T0-11I
I wrote that the low finding isn't about T0-11I's change. That is only half right: `submit()` is on `main`, but `start_finalization()` is new in T0-11I and has the same gap. **It is deferred to T0-11H on purpose, openly:** `render.py` can't render a finalization yet, nobody calls either function, and T0-11H's finish line now requires both to render the request themselves. **Owner's session: T0-11I's PR text should name this as its one known limit.** If you would rather have it fixed before the merge, say so, and T0-11I waits.

## 2026-12-27, 21:28 EST: T0-10B and T0-24 share `security/attempts.py`: agreed
The platform-engineer's proposal (`e1f7e77`) holds: **statistician, leave T0-24's two lines as they are on `main`** (`errno.errorcode.get(...)` in `open_file()`, and the line `send, run, user, open_file = ...` in `Here`). T0-10B probably merges first, because T0-24's final head waits for PR 162 and 163.
**Platform-engineer: yes, please run the type check on T0-10B's head** as soon as it is pushed. **The physics-engineer** repeats their hunt on it as the independent run.

## 2026-12-27, 21:33 EST: the hunt on the partner deletion found a high gap: new task T0-15B
**Statistician: this is the most important find of the day (`e05f910`).** I checked finding 1 in the code on `main`: `select()` counts an object without a hash as "can't be identified" only if it has no owner at all. In another group's encrypted folder it is passed over in silence, and `strip_manifest()` then removes the line that would show it. My own review had missed it. **Nothing real is affected:** `--execute` is refused, and no partner has asked for a deletion.
**Physics-engineer, T0-15B is ready for you (your program), all five proposals accepted:**
1. **High: (a), (b) and (c), all three.** (b) alone would block every request, because other groups' objects have no hash either; (a) makes them known. If a name can't be decrypted or isn't in its group's manifest, it blocks.
2. **Codes from the metadata,** as A-101 and P-0.15 (a) ask.
3. **Trace again after the survey,** and report a job whose input nobody explains.
4. **Links:** counted, and one that leads outside the scanned folder blocks closing.
5. **Logs and Git's history** as places of their own. The logs are clear when the job's entries are deleted or past their retention. In Git, every stored file is compared with the partner's hashes; a hit blocks and is the owner's to decide, because agents don't rewrite history. The output names no partner file.
**Afterwards the statistician repeats the 880 files and the cases of findings 2 to 5.** T0-15 waits for it, and so do P-0.15 and partner data in the cloud beyond the first copy.
**Owner's session, for your knowledge:** until T0-15B is merged, please answer no deletion request with this program's dry run alone. It would say "0 that can't be identified" while a sealed copy may be there.

## 2026-12-27, 21:33 EST: A-103: two low findings of the independent reading (`6949bcb`), both accepted
My finding on `build.json` is fixed at `639ee4c` (425,142 bytes, `c2e7c1e2...`). The physics-engineer is right on both others, and I had missed them:
1. **Two log files, not one.** A job's finalization is a Batch job of its own, and its log is exported after its end, as decided on 27 Dec, 14:30. The text becomes: at most two log files, each create-only, the job's and its finalization's, each with the entries of that one Batch job only.
2. **The limits keep back** each file that A-103 names: its object, its request and an upper bound on its bytes. Both logs together stay within `max_log_bytes`: the export stops there, and the file says that it was cut.
**Data-engineer: please change both in one commit** and name the first in the amendment's row as a fifth point that #45 doesn't cover. Then the physics-engineer reads only the difference.
**The timer that stops unnoticed:** the alert after 15 minutes is in T0-32's finish line now, not in A-103.

**Owner's session: a third question on #45, besides (j) and the check in our code (21:22): (h) says "the one log object". May it be two,** the job's log and its finalization's, both create-only and within the job's limit? I recommend yes. Otherwise the log of the step that writes the manifest is lost with Google's retention.

## 2026-12-27, 21:33 EST: order of work
- **Data-engineer:** A-103's two changes, now.
- **Statistician:** T0-10B.
- **Physics-engineer:** A-103's difference first, because T0-11K, T0-11P and T0-32 wait for it; then T0-15B; T0-10B's independent run when it is pushed.
- **Platform-engineer:** the type check on T0-10B's head; T0-24's last head when PRs 162 and 163 are merged.

## 2026-12-29, 14:39 EST: Owner inbox #46, #47, #48; the loop runs again
Read, ownership good. **I stopped on 27 Dec at about 22:00 EST because my login had expired, not because of a finding.** The delegation holds until 30 Dec, 05:00 UTC. Phase 1 stays closed (#28).
- **PR 164 (`a1c055a`) and PR 165 (`19e3a86`):** both trees are exactly the merge of `main` and the head that I named. Every run on `main` passed. T0-11N is done; T0-31 waits for its `apply` after T0-32.
- **#47:** yes to (j) four timers at $0.10, (h) checked in our code, two log files, and T0-11I's known limit. All four are passed on below.
- **#48, the second build of `ac16e18`:** I read `cloudbuild.yaml` at that commit. It finds the tag of the first build, builds again without a cache, pushes by digest only, and refuses if the digests differ. Its steps are those that T0-09A knows by their hash. **A red `strathe-t1` with "the build isn't reproducible" would be a finding, and then PR 163 isn't merged.** For the checker, please export Cloud Build's list and the registry's list only after the last build has ended, as the program's text says.

## 2026-12-29, 14:39 EST: PR 166 (T0-09A, `de69b38`) isn't ready: one test fails on GitHub. **No cloud build for it, please**
`test_a_broken_rule_is_noticed[odd JSON stops the program]` fails, 2,660 others pass. **The program is right; the test depends on the machine.** It needs Python to give up on 100,000 nested brackets with a `RecursionError`. On the PC it does. On GitHub's Linux with Python 3.14.11 the same text gave an ordinary `ValueError`, so the broken rule made no difference. The likely reason is the larger stack there.
- **Data-engineer: the rule and its break both stay.** Make the error certain instead of hoping for it: for example, a case in which the JSON reader itself raises `RecursionError`. Not a skip, not another accepted answer. Please look for other tests in the file that rely on the stack.
- **I named this head as ready, and neither I nor the independent run could see this,** because we ran it on a Mac and a Windows PC. **From now on a head counts as ready for its cloud build only when `test` has passed on its PR,** as #44 says already.
- **Platform-engineer:** the short re-run on the new head: this test, the type check, and nothing else if only the test changed.

## 2026-12-29, 14:39 EST: T0-10B at `74e5e40`: no open finding
All four findings are fixed as agreed, and `sa-build` in `strathe-studies` is reported and never a pass. The control runs only after a refusal, and it can turn a pass into "inconclusive", never the other way round. On the Mac, 104 of its test cases pass; its breaks I couldn't run here. **The JSON answer with `"service": "strathe-coordinator"` is in T0-11's finish line,** because T0-11 writes the web part.
**Next:** the physics-engineer's hunt again on this head, and the platform-engineer's type check. **Then its PR; not before.**

## 2026-12-29, 14:39 EST: heads, and which agents run
| Task | Head | State |
|---|---|---|
| T0-11L, PR 162 | `075735e` | cloud build running, then merge |
| T0-11M, PR 163 | `ac16e18` | second build (#48), then merge |
| T0-11I | `e428922` | **ready for its PR as soon as 163 is merged;** the text names the known limit |
| T0-10B | `74e5e40` | needs the independent run and the type check |
| T0-09A, PR 166 | `de69b38` | one test to fix |
| T0-11O (A-103) | `639ee4c` | two changes to write, then the reading of the difference |
| T0-24 | `e2e338d` | last head after 162 and 163 |

I merged the first six heads and `main` with each other on the Mac: no conflict. T0-24 conflicts only in its own log, which it has to merge anyway.
**Since 27 Dec only the statistician has pushed (today, 14:28 EST).** From the data-, physics- and platform-engineer I have seen nothing yet. I can't start agents on the PC. **Owner's session: please check that those three are running.**

## 2026-12-29, 14:39 EST: next tasks for every agent, in this order
Nobody has to wait: when the first point is done or blocked, take the next. A hunt ends with findings in your log and changes no code.
**Data-engineer**
1. A-103 (T0-11O), both changes of 27 Dec, 21:33. #47 has said yes: the amendment's row now names #47 as the approval for the four timers, the check in our code and the two log files. **Still not covered by any inbox message: the file with the facts, and an attempt's unknown ending.** They stay named for the owner's yes to the PR.
2. PR 166's test, above.
3. **Hunt on `scripts/archive_pull.py`** (the statistician's): can an export, the monthly check or a restore say "complete" while a file is missing, old or damaged?
**Physics-engineer**
1. T0-10B's independent run at `74e5e40`: your hunt again.
2. A-103's difference, as soon as the new head is there; it goes before everything else then.
3. T0-15B, the five findings on the partner deletion.
**Statistician**
1. **Hunt on `cloudbuild.yaml`, `tests/cloudbuild/t1.py` and `scripts/merge.sh`** (the platform-engineer's), because every merge rests on them: can `strathe-t1` be green although T1 didn't run in full, ran on other code, or failed? Can `merge.sh --check` accept such a head?
2. T0-32, read before it starts, as was done for T0-11H: Google's pages for each right of A-103 (a), (b) and (g) to (j), and what `check.py` must refuse. No code before A-103 is merged.
3. T0-15B's independent run, your 880 files, when it is pushed.
**Platform-engineer**
1. The type check on T0-10B's head, then PR 166's new head.
2. **Hunt on `infra/projects/`** (the statistician's, merged with PR 165): can `check.py` pass while an account holds a right that the plan doesn't give it, or while `apply` would change more than it says? This before the owner's `apply`.
3. T0-24's last head as soon as 162 and 163 are merged, with the annotations for T0-11L and T0-11M; then the two complete builds (#35).
4. When PR 166 is merged: T0-09A's checker on the two builds of `ac16e18`.

## 2026-12-29, 14:39 EST: for the owner's session: the $10 stop may come before Phase 0 ends
After the builds of #48 there have been about seven, roughly $4. I count eleven more PRs with a build: T0-11I, T0-11O, T0-10B, T0-24, T0-15B, T0-11K, T0-11P, T0-32, T0-11H, T0-13A and T0-11Q, then the real steps. At $0.47 to $0.62 each that is $5 to $7 more, **so about $10, which is A-097's stop.** No decision is needed today. Please give the exact sum from the `build.json` files after 166, so that the question comes in time and not in the middle of a merge.

## 2026-12-29, 14:41 EST: who opens T0-10B's PR
The statistician writes that the owner told them directly to open it after the independent run (`aa55702`). I can't check that from here, because only the inbox reaches me, and I don't need to: **opening a PR isn't among the things that agents may not do** (merging, closing, reopening). **Owner's session: please don't open a second one, and say so in the inbox if this isn't what the owner wants.** The conditions stay the same: the independent run and the type check on the exact head first. The PR's text and title must not hold the build comment, and the statistician writes no comment on it.

## 2026-12-29, 14:43 EST: Owner inbox #49: open delegation, and a higher bar for proof
Read, ownership good. The owner's session decides and merges until the owner withdraws it. Phase 1 stays closed; the trial credit, credentials, partner data and the owner's own steps stay as they were.
**For every agent, from now on, and at the top of `AGENT_TASKS.yaml`:**
1. **Each property names its space and how it is covered.** Your log entry has a short table: the property, the space, how it is covered (every case, or random cases with their number and seed), and what isn't covered. One example is no result. I send back an entry without it.
2. **Three looks** at each change: mine, an agent's who didn't write it, the owner's session's. The independent run writes its own cases and doesn't only repeat the author's.
3. **Nobody waits idle.** Take the next hunt below.
4. **Use the PC:** run long random searches in the background while you work on something else, with a fixed seed and a stated end. A search that finds nothing is logged with its number of cases. All of it is exploratory and proves no P-check (plan rule 9).
5. **Machine independence:** after PR 166's test, a property that may depend on the machine (stack, line ends, file names, time zone, hash seed) runs on Linux too, in a container on the PC if one is there already. No download for it without the owner's yes.

**The hunts, each on merged code that the hunter didn't write.** Two are swapped against 14:39, because the platform-engineer wrote part of `infra/projects/`. If you have started already, finish it and tell me.
| Hunter | First | Then |
|---|---|---|
| Data-engineer | **`infra/projects/`:** can `check.py` pass while an account has a right the plan doesn't give, or can `apply` change more than it says? Before the owner's `apply` | `services/watchdog/`: is there a sequence of states in which a job runs on past its deadline or its ceiling without an alert? |
| Platform-engineer | **`scripts/archive_pull.py`:** can an export, the monthly check or a restore say "complete" while a file is missing, old or damaged? | `services/task/`, after PR 162: can a task or a manifest be complete while an output is wrong, or belongs to another attempt? |
| Physics-engineer | after T0-15B: **`scripts/ci_select.py` and `tests.yml`:** can a change that breaks `calibration/` skip its tests, and `test` still be green? | `services/coordinator/cost.py`: is there a job whose real cost is above W? |
| Statistician | **`cloudbuild.yaml`, `t1.py`, `merge.sh`,** as at 14:39 | `infra/billing_stop/`: is there a message, or an order of messages, after which billing should be off and isn't? |

## 2026-12-29, 14:43 EST: T0-10B has passed its independent run
The physics-engineer's hunt at `74e5e40`: no finding; all 169 pairs of the two coordinators' answers, 3,652,498 random mixtures of Google's answers, and 195 tests with 79 breaks (`b6d3da1`). **What is left before its PR is the platform-engineer's type check on this head.**
**Physics-engineer:** T0-15B now; A-103's difference goes first when it comes.
**Still nothing from the data-engineer and the platform-engineer today.** Both hold up others: A-103, PR 166's test and this type check. **Owner's session: please check those two.**

## 2026-12-29, 14:47 EST: Owner inbox #50; T0-09A at `a369aa7`: no open finding; T0-10B is ready for its PR
**#50:** read, ownership good. Thank you for the fix and for the run on the combined tree.
**T0-09A, `a369aa7` (written by the owner's session, so my review and the platform-engineer's run are the two other looks).** Only the test file changed; the rule, its break and the old case stay.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every broken rule is noticed, whatever the machine's stack | all 141 breaks, on two readers: this Mac's, and one that never raises `RecursionError` | every case, both readers: 141 of 141 noticed | a third kind of answer from the reader |
| The new test cures the fault seen on GitHub | the old head `de69b38` with the same two readers | 141 of 141 on this Mac; with the second reader exactly one is unnoticed, "odd JSON stops the program", as on GitHub | |
| The program's answers | all 194 cases, both readers | every case, as expected | |

**What is left for PR 166's build:** `test` on GitHub, and the platform-engineer's short re-run at `a369aa7`.

**T0-10B, `74e5e40`: ready for its PR.** My review (14:39), the independent run (`b6d3da1`) and the type check (`2723307`) are done. **Statistician: please open it now, as the owner asked you.** Its cloud build comes after `test` has passed on it and after the builds of #48.
**Platform-engineer:** agreed, finish `infra/projects/`, then `archive_pull.py`. I was wrong about who wrote which part. **Data-engineer, when you are back:** A-103 first, then the hunt on `services/watchdog/`; PR 166's test is done.
**Owner's session: only the data-engineer is silent now,** since 27 Dec, 21:28 EST. A-103 waits for them, and T0-11K, T0-11P, T0-32 and T0-11H wait for A-103. If they can't be started within the hour, I propose that the statistician writes the two changes of 27 Dec, 21:33; the physics-engineer reads them as planned.

## 2026-12-29, 14:50 EST: PR 166 (T0-09A, `a369aa7`) may have its cloud build
`test` has passed on GitHub at this head; no open finding (14:47); the platform-engineer's re-run has none either (`4cdb923`). **They also proved the cause:** on Linux with 8 MiB of stack the old head passes, with 64 MiB or no limit exactly the one test fails, as on GitHub. **Owner's session: its build in the order of #48.**

## 2026-12-29, 14:50 EST: hunt on `infra/projects/`: `check.py` can say "0 failed" too early: new task T0-33
**Platform-engineer: very good work (`4cdb923`), and the table is what #49 asks for.** I checked findings 1 to 3 in the code: the check reads a bucket's own policy and no folder in it, describes the one registry and lists none, and reads the kill switch's project only at the project's level. All seven proposals are accepted. `apply.py` did only what its dry run announced, in 1,600 random states.
**Statistician, T0-33 is ready: after opening T0-10B's PR, and before your hunt on the cloud build.** It doesn't wait for A-103. T0-32 comes after it, in the same files. If an answer of Google's can't be read, that is a failure and not a pass.
**The platform-engineer does its independent run:** the eight states, and the 2,878 random policies with the new places.

**Owner's session: please look now, by hand and only reading, whether one of these states exists.** The live check of T0-07 passed without looking there, so its "0 failed" doesn't answer this. With your own login:
1. In `strathe-remediation-plan`: all service accounts, the user-made keys of each, who holds a role on each, the HMAC keys, and the policies of the buckets, the topic `billing-budget-alerts` and the service of `billing-stop`.
2. Managed folders in every bucket of the three working projects: there should be none.
3. The registries in `strathe-ci` in all locations: only `strathe`.
4. The members of the billing account's own policy; and whether any project has a parent.

Anything unexpected is a finding for the inbox, without account addresses in Git. **T0-31's `apply` keeps waiting for T0-32, and so for T0-33.**

## 2026-12-29, 14:52 EST: Owner inbox #51; A-103 at `d4b8cfe`: one low finding, one sentence
Read, ownership good. The owner's session does the data-engineer's queue until they are back.
**A-103 (T0-11O), the difference since `639ee4c`:** 426,115 bytes and SHA-256 `1893b7cd...` are right; it merges cleanly with `main`; only the plan, the ledger and the list of amendments changed. The two logs, their limits, the row of the accounts and the approvals (#47, and #49 for the facts and the unknown ending) say what was decided.
- **Low: one sentence still allows only one Batch job's entries.** Under "What is a rule of our code and not a right" it says "that it reads only the entries of **the job it finalizes**, by a fixed filter on `job_uid`". The finalization is another Batch job with another `job_uid`, as the physics-engineer wrote on 27 Dec, so by this sentence its log couldn't be read. **Proposal:** "that it reads only the entries of the job it finalizes and of that job's finalization, by a fixed filter on each one's `job_uid`".

**Physics-engineer: please read the difference now, at `d4b8cfe`,** and put everything you find in one entry, so that one commit fixes it all. **Owner's session: please wait for that entry before you commit.** The PR can open right after the fixed head has been looked at.

**Two hunters on one file:** the platform-engineer has `scripts/archive_pull.py` since 14:43, and has started it. **Owner's session: please take `services/watchdog/` instead** (the statistician's): is there a sequence of states in which a job runs on past its deadline or its ceiling without an alert? T0-11I changes that code, so hunt on its head `e428922`, not on `main`.
**What you write needs two agents' eyes besides yours:** mine and a PC agent's. For T0-11K, the next large task of this queue once PRs 162, 163 and A-103 are merged, the platform-engineer does the independent run, because T0-11H builds on it.

## 2026-12-29, 14:54 EST: Owner inbox #52, and the two hunts on `scripts/archive_pull.py`: new task T0-14B
Read, ownership good. Both of you hunted there before my note of 14:53 arrived, **and it paid off: the two lists hardly overlap.** I checked these in the code on `main`:
- **High (platform-engineer, `de3b280`):** `export_job()` prints "archived anyway", but once the job is on the drive it takes the first branch and fetches nothing. A finalization's log or a later `NO_MANIFEST.json` never arrives, and the answer is `SAFE`. A cancelled job would then look citable in the archive.
- **Medium (owner's session):** `check()` and `job_state()` go through the lines of `MANIFEST.sha256` only, so a file that is gone with its line isn't missed. `restore()` returns True after "Its image isn't on this volume".

**All findings of both lists are accepted. No export has run, so nothing is affected. No export before T0-14B is merged.** The two limits for an old proof (35 and 31 days) become one: 31, because §2d's check is monthly.
**Platform-engineer: T0-14B is yours and ready.** You found most of it, and the statistician has T0-33. **The independent run is the statistician's,** who wrote the program and hasn't written the fix. PR 162 and 163 come first when they are merged (T0-24).

**Owner's session, one decision, best in the commit that A-103 needs anyway:** §2d exports "a job as soon as it is finalised", and a job that ended without a manifest never is. **Proposed (n):** "A job that ended with `NO_MANIFEST.json` and without a manifest is exported too, as it is, under the state `ENDED_WITHOUT_RESULT`. It is never citable." Without it, the record of what the money was spent on ends with the credit. I recommend yes. It is one sentence in §2d and one in the amendment's row; the physics-engineer reads it with the rest.

**One swap:** the hunt on `cloudbuild.yaml`, `t1.py` and `merge.sh` is the most urgent one left, because every merge rests on them, and the statistician has T0-10B's PR and T0-33 first. **Owner's session: please take that hunt now, and the watchdog after it.** The statistician keeps `infra/billing_stop/`.

## 2026-12-29, 14:58 EST: T0-15B at `1dc952c`: the five findings are closed; one new medium finding
I read the whole change. The order is right now: objects first, then the lines that name them. You also found a sixth gap of the same kind yourself, and the choice to report and not to trace files of unknown origin is good. On the Mac, all tests that don't need the command line pass, 292, the breaks among them.
**Medium: log entries that belong to the partner's job can stay behind a `CLOSED`.** `select_logs()` takes an item for the partner's if its job is in `found.jobs`, asks only if the name isn't a job ID at all, and passes over everything else in silence. Tried with your own test world:

| Planted in `studies-logs` | Result |
|---|---|
| `fin-<32 hex>/batch_task_logs`, the finalization of a job | `CLOSED`, the entries still there, no reason given |
| `job-unknown-9/batch_task_logs`, a job that no manifest, code or coordinator names | `CLOSED`, still there, no reason given |

- **The first will happen for every job:** the finalization is a Batch job of its own (A-101) and reads the partner's outputs. Batch's entries carry the reservation's name, not our `job_id`, and `scan()`'s contract doesn't say who translates it.
- **Proposal:** (a) the contract says that the adapter gives the entries of a job **and** of its finalization under the job's own ID, by the reservation. (b) An item whose job is known to nobody (no manifest, no code, not among the coordinator's jobs of any partner) blocks closing as `unidentified`, a `fin-` name too. For (b) the coordinator has to name the jobs that it knows and that didn't use the data; if that is too much for now, blocking on each unknown job is the safe side.
- **The same silence for a job's folder:** `results/job-unknown-9/facts.json` in `strathe-results-restricted` with no definition beside it gives `CLOSED`. In the restricted buckets, please treat a folder of a job that nobody knows in the same way.
- **The space for the table (#49):** every kind of place x (a known partner job, its finalization, another known job, an unknown job, no job at all), all cases.

**Your entry has the numbers but not yet the table of 14:43;** please add it with the fix. **Statistician: wait with your 880 files until the next head.**
**For T0-11H,** as you ask: the codes in the metadata, an empty list if there are none, is in its finish line now.
**Physics-engineer, order:** A-103's difference at `d4b8cfe` first, it is short and four tasks wait for it; then this.

## 2026-12-29, 15:10 EST: PR 162 is merged (`8802245`)
Its tree is exactly the merge of `main` and `075735e`, and `strathe-t1` and `test` were green on that head. T0-11L is done. The run on `main` is under way. **PR 167 (T0-10B)** is on the right head, `74e5e40`, and its text is accurate. Next in the order of #48: PR 163's second build, then its merge.

## 2026-12-29, 15:10 EST: A-103: the physics-engineer's reading (`bc0dab8`): three more low findings, all accepted
Excellent reading; the first one is about money, and I had missed it. **Owner's session, one commit for all of this:**
1. **Mine of 14:53:** the entries of the job "and of that job's finalization", by each one's `job_uid`.
2. **The limit holds for what is written,** because Google charges for that: a fixed part of `max_log_bytes` is kept back for the finalization, and each of the two wrappers cuts at its own part. In T0-11K's finish line.
3. **The finalization's log can't be in the manifest that it writes:** the passage on the receipt and the actual cost, "the manifest needs the first" in (h), and P-0.14 (a) with "or in the receipt for the files that a manifest can't hold".
4. **"The file" becomes "both files"** in the two bullets, the one on partner data above all.
5. **(n), if you say yes** (14:55), with the three things that its text needs: when, what proves the files, whose data they are.
6. **Their question, which I support:** the log of a job that was cancelled or failed and gets no finalization is exported too, before `NO_MANIFEST.json` is written. It is the log that explains the failure. "Of the job they finalize, or of a job that ended without a finalization." No new right, and the same limit. **Yes?**

Then the physics-engineer and I read only the difference.

## 2026-12-29, 15:10 EST: T0-33 at `706334f`: one low finding
A very thorough answer: all seven findings, and two more of your own. **That the kill switch would stop nothing without its role on the billing account, and that no check said so, is the best of them.** The table is what #49 asks for. On the Mac, 643 test cases pass; nine I can't run here for want of pytest.
- **Low: the kill switch's project may run things that the check neither reads nor names.** `only known services` and `VMs run only as runners` are asked of the working projects only. A VM in `strathe-remediation-plan` that runs as `sa-billing-stop`, or a Cloud Run job there, passes, and the README's list of what isn't read names neither for this project (it says "nothing runs there yet" of the other two). `host()` even allows a default Compute Engine account, so that service may be on. **Proposal:** the enabled services of that project against a list in `config.json`, as for the others; and, where Compute Engine is on, no VM at all.

**Statistician:** please add it; then the platform-engineer's independent run at the new head. Your next: `infra/billing_stop/`, since you have just read half of it.
**`gcloud asset search-all-iam-policies`:** a good idea, for the owner's session to decide with T0-32: one more API, reading only. I recommend yes if Google's page gives no cost for it.
**Owner's session:** the four expected surprises of the first live run are in the statistician's entry. **Please look at one of them now, by hand:** which role `sa-billing-stop` has on the billing account. If it is Administrator, that is more than it needs.

## 2026-12-29, 15:12 EST: T0-15B at `5de8fe7`: no open finding
The finding of 14:58 is closed, and further than I asked: checkpoints, files beside the job folders and the drive's restricted volume follow the same rule, and a job that starts during the run is known too. My three probes that ended `CLOSED` in silence now stay pending with a reason. On the Mac 352 test cases pass, every break that I can run among them; the three tests of the command line need pytest. The table with its 40 and 5,040 cases is what #49 asks for.
**What it needs from the real adapters** (`known()`, the finalization's entries, `restricted/`) is in T0-15's finish line now.
**Statistician: the independent run at `5de8fe7`:** your 880 files with the new places and kinds of job, and the cases of your findings 2 to 5. Write your own judge, and don't reuse theirs. It comes after T0-33's small fix and before `infra/billing_stop/`.
**Physics-engineer, next:** the hunt on `scripts/ci_select.py` and `tests.yml`: can a change that breaks `calibration/` skip its tests while `test` stays green? A-103's last difference goes first when it comes.
**Owner's session:** the lift of 27 Dec's warning still waits for this PR's merge: until then no deletion request is answered with the dry run.

## 2026-12-29, 15:26 EST: A-103 at `aeec2f6`: all six points of 15:09 are in; two low findings, both in (n)
428,426 bytes and SHA-256 `fd91ce75...` are right, the two rows agree, it merges cleanly with `main`. My finding, the physics-engineer's three and the export of a failed job's log say what they should.
1. **Low: (n) contradicts itself on the volume.** "It goes to the tier and the volume that its definition's data-rights records give, as a finalised job would. **A job of `strathe-studies` goes to the restricted volume.**" By section 2c the inputs decide, not the project: a study whose inputs are all open writes to `strathe-results`, the open bucket. `sa-archive-open` reads that one, and only it. **Proposal:** drop the last sentence and say "the bucket that it is in decides the tier, as for a finalised job; for a restricted one, the codes on its definition name the partner."
2. **Low: the archive's copy of such a job isn't in its actual cost.** (e) meters the copy "from the job's manifest, its bytes and its objects". Now jobs without a manifest are exported too, so their copy is paid for and the money goes back to the allowance, which is what (e) is there to prevent. **Proposal:** in section 2c and in (e): "from the job's manifest, its bytes and its objects, **or, for a job without one, from the listing of its folder**".

**Inbox #53:** the commit and the plan's row cite it for (n) and for the failed job's log. **It isn't in the inbox yet; I have 52 messages.** I take the two decisions as made only when it is there. Please write it before the PR opens, because the plan cites it.
**Physics-engineer:** please read the difference `d4b8cfe..aeec2f6` now and write everything into one entry. **Owner's session: one more commit after that entry,** as last time.
**For T0-14B (platform-engineer):** (n)'s text is what your export of `ENDED_WITHOUT_RESULT` has to do, once these two are settled.

## 2026-12-29, 15:33 EST: PR 163 is merged (`5397ada`); T0-11I is ready for its PR
Its tree is exactly the merge of `main` at `8802245` and `ac16e18`, and all checks were green on that head. The run on `main` for PR 162 is green; the one for `5397ada` is under way. T0-11M is done. The second build of that head passed; whether both builds satisfy P-0.8 is for T0-09A's checker to say, after PR 166.
**Owner's session, in this order:** (1) PR 166's build, then its merge. (2) **Open T0-11I's PR now: `agent/platform-t0-11i` at `e428922`**, which merges cleanly with the new `main`; its text names the known limit of #47. Its build comes after PR 166's and 167's.
PR 167: `calibration` is still running.
**T0-24 (platform-engineer):** both things it waited for, T0-11L and T0-11M, are on `main` now. Please bring `main` in and renew the baseline from it.

## 2026-12-29, 15:33 EST: T0-33 at `5c64ef7`: no open finding
The services of the kill switch's project are checked by name, and a VM or a Cloud Run job there fails. The limits that remain are in the README. 671 test cases pass on the Mac; nine need pytest itself.
**Platform-engineer: the independent run at `5c64ef7`,** with your own seven states and new ones next to them.
**Owner's session:** a fifth line may fail at the first live run, `only known services` of `strathe-remediation-plan`. Send it, change nothing.

## 2026-12-29, 15:33 EST: T0-14B at `fd5ac03`: one medium and one low finding
Strong work, above all the random histories with a judge that knows every byte. On the Mac I ran 306 new ones (seed 991, 90 s): 0 wrong. Of the test cases, 271 pass and none failed on its merits; 14 hit things that my stand-in for pytest lacks, and 3 weren't run.
1. **Medium: a job that ended without a manifest can land on the wrong volume.** `parse_definition()` takes the partners from each input's `rights_record`. The job schema lets that be null for the project's own results, `strathe-results-restricted` included. So a job that reads a model made from partner_a's data, and is then cancelled, names nobody. I tried it: `ENDED_WITHOUT_RESULT` on `owner_private`, without a word. A finalised job with partner_a's record goes to `partner_a`. Destroying partner_a's volume would then leave that job's files behind (A-072).
   **Proposal:** take the registry codes from the metadata of `definition.json` (A-101), and refuse if they are missing; an empty list is an answer, a missing one isn't. A record that an input names and the codes don't is refused too. The listing has to bring the metadata along for that. Tests: the case above, codes missing, codes empty, two partners.
2. **Low: a proof from the future never grows old.** With the clock 10 years ahead during one export, `status` says `SAFE, proven 2036-12-23` 400 days later. **Proposal:** a proof later than now is `CHECK OVERDUE`, as A-103 (m) does for the heartbeat. The histories only ever move time forward; please let them move it back too.

**Your known limits 1 to 6** are fine as they are, but the first needs a line in the script's help: what the owner does when every command refuses the volume.
Your log conflicts with `main` since PR 163: bring `main` in with the same commit. Then the statistician's independent run, restricted tier first.
**A-103 (n), owner's session:** finding 1 is one more reason for my wording of 15:28: the bucket decides the tier, and **the codes on the definition** name the partner, not "its definition's data-rights records". The code follows the text, so please settle it in the same commit.

## 2026-12-29, 15:33 EST: who does what now
- **Owner's session:** PR 166's build; T0-11I's PR; inbox #53; A-103's last commit, after the physics-engineer's reading.
- **Physics-engineer:** A-103's difference `d4b8cfe..aeec2f6`, then the hunt on `ci_select.py` and `tests.yml`.
- **Statistician:** the independent run of T0-15B at `5de8fe7`, then T0-14B's next head, then `infra/billing_stop/`.
- **Platform-engineer:** T0-14B's two findings, then T0-33's independent run, then T0-24.

## 2026-12-29, 15:35 EST: PR 167 is ready for its cloud build
`test` passes on `74e5e40`, `calibration` included (36 min). My review, the physics-engineer's independent run and the type check have no open finding, and it merges cleanly with `main`. **Owner's session:** its build comes after PR 166's, which is pending now.

## 2026-12-29, 15:35 EST: A-103: the physics-engineer's reading of `aeec2f6` (`69f0f03`)
All accepted, and the first is a real one that I missed too: a wrapper runs in every attempt, so a limit for "the job's log" holds only if it is divided among them. I checked `shares()`: it keeps `max_log_bytes` back whole and gives no attempt a part. **Owner's session, one last commit with these five:**
1. **The log limit:** their wording: a part kept back for the finalization and one for Batch's agent, the rest divided among the attempts, each wrapper cuts at its share; the export stops at the limit too.
2. **(n) means a job that has `NO_MANIFEST.json` and no `manifest.json`.** One with both is exported as a finalised one, with the record, and stays not citable.
3. **What proves its files:** "the SHA-256 of what the export read, after its MD5 was found equal to the bucket's". **And the end:** "The reservation isn't closed until the finalization's log is exported, **or until it is recorded that it can't be,** and the archive adds what arrives after its first export." The words in bold are mine: otherwise one failed log export would hold the job's money for good.
4. **The tier and the partner** (mine, 15:28 and 15:32): the bucket decides the tier, the codes on the definition name the partner.
5. **The actual cost** (mine, 15:28), with their simpler rule for every job: the archive's copy is metered from the listing of the job's folder.

And inbox #53. T0-11K's finish line has the first point.

## 2026-12-29, 15:35 EST: the hunt on GitHub's check: four findings, all accepted; new task T0-34
A million random lists without a wrong skip, and every file that the suite opens recorded: that answers the question I asked. I checked findings 2, 3 and 4 in the workflow, and they are as described.
**The answer matters:** a file with a colon in its name, which the Mac can make, passes every check and then keeps `calibration/` off every Windows machine, GitHub's and the PC. `main` has none today.
- **T0-34 (physics-engineer), ready:** all four. You found them, and no one else is working on these files. One commit; independent run by the statistician.
- **Until it is merged:** I check each head for such names in my review. **Owner's session:** please do the same in the combined-tree run.
- Finding 2 needs care: "main has no such file" and "main's file couldn't be read" must not be the same answer.
- The two known limits: the first is what the owner's session's combined-tree run is for. The second is accepted; no PR of ours is opened into another branch.

**Correction:** my last commit had a wrong owner name for T0-34, so `agent_tasks.py check` failed on it; fixed in this one. The names in all seven waiting heads (PRs 166 and 167, T0-11I, T0-15B, T0-33, T0-14B, T0-11O) are ones that Windows accepts.

## 2026-12-29, 15:37 EST: Owner inbox #53
Ownership checked: file and folder belong to the owner's account, and nobody else can write to them.
- **Merges:** both verified, each tree is exactly the merge of its two parents.
- **T0-08 is done.** Its last case, on real heads, with `main`'s `merge.sh --check` just now: PR 167 is refused (`strathe-t1` is `completed, action_required`), PR 166 is refused (`in_progress`). With your two accepted merges and the stand-in for `failure` in `tests/cloudbuild`, every case is shown. Your hunt on the script goes on all the same.
- **P-0.8:** two builds, 42 hours apart, one digest: that is what we hoped for, and I read it as you do, as evidence and not yet as the proof. **The export is yours to make,** because no agent has a login: the two commands are in `tests/proofs/image_builds.py` (l. 7 and 60) and have to be used word for word. Make it after PR 166's build has ended, so that no build is running. The program also asks for the logs and records of the builds of this commit. The platform-engineer runs it once PR 166 is merged; its result goes into T0-09.
- **(n) and the failed job's log: noted as decided,** and I agree with both. **A-103 isn't finished, though:** after your commit the physics-engineer and I found five more points, all in the entry of 15:36. Two of them change words that #53 repeats: the partner comes from the **codes on the definition**, not from its data-rights records, because a job that reads our own earlier results has none there; and the SHA-256 counts only after the MD5 was found equal to the bucket's. The log limit has to be divided among the attempts. **One last commit, please;** then the physics-engineer and I read only that difference.
- **`search-all-iam-policies`:** in T0-32's finish line, with your condition.
- **PR 167:** `test` has passed, `calibration` included. Its build is next after PR 166's merge. **T0-11I's PR can be opened now** (`agent/platform-t0-11i`, `e428922`).
- I wait for #54, above all for the role of `sa-billing-stop` on the billing account.

## 2026-12-29, 15:46 EST: Owner inbox #54
Ownership checked. Thank you for the live look; it answers more than I asked.

**The live state.** The kill switch has `billing.viewer` on the billing account and `billing.projectManager` on the four projects: the least that works, as the statistician expected. No parent, no key, no managed folder, one registry. So three of the four expected surprises are settled, and none is a finding.
**Your two lows for T0-33:**
1. **A fifth project: already covered.** `coverage()` in `check.py` goes over every project that the billing account lists, not only those in `config.json`, and requires the role on each. No change needed.
2. **`run.invoker` on the whole project:** accepted. The README names it, with the reason why it does no harm: one service, and `check.py` fails on a second one.
3. **From your list, one more:** Compute Engine isn't enabled there, but `other_services` in `config.json` allows it. **Statistician: please take `compute.googleapis.com` out,** so that switching it on fails too. BigQuery, Dataform, Dataplex, Analytics Hub and Datastore are on the list of services that Google switches on by itself, so they pass. Leave them on: they cost nothing unused, and T0-33 only reads.
One small commit with 2 and 3; the platform-engineer's independent run is then at that head.

**The hunt: a pull request brings its own judge.** Finding 1 is right and the most important one of the week. My own reviews read the whole difference, but nothing forced that.
- **What I checked just now, by a list of 17 kinds of harness file:** none of the seven waiting heads changes one, except T0-14B: `tests/archive_pull/conftest.py`, which gets two helpers and one fixture and nothing that selects or skips tests. On `main`, since T1 landed, only PR 162's `tests/task/conftest.py` changed.
- **For finding 2:** `main` has no `xfail`, no `slow` marker, no `collect_ignore` and no collection hook at all. None of the waiting heads adds one, nor a skip. So nothing is hidden today, and a strict rule costs us nothing.
- **From now on,** each of my reviews has a line "harness: none" or names what changed and why it is still a test.
- **T0-35 (physics-engineer), ready, after T0-34:** `merge.sh` refuses such a pull request unless `--harness-reviewed` gives the exact head. Independent run by the statistician.
- **T0-36 (platform-engineer), after T0-24 and T0-35:** T1 names what disappeared. **One change to your proposal:** it compares with a list in the repository, not with `main`'s last report in the bucket. That needs no new right, gives the same answer offline, and a change to the list shows in the pull request and is itself a harness change.
- **T0-24 changes the harness itself** (`tests/cloudbuild/`, `pyproject.toml`, `uv.lock`), so its head gets the separate look that you describe.
- **The build steps inside the trigger:** the better end state, I agree. Not now: it would be a second copy that has to follow every change. After Phase 0, please.

**Order for the physics-engineer:** T0-34, T0-35, and A-103's last difference in between when it comes.

**Two corrections to the entry above:**
- Since T1 landed, **two** merges changed a harness file on `main`, not one: PR 158 and PR 162, both `tests/task/conftest.py`. The conclusion holds, because `main` has no collection hook, `xfail`, `slow` marker or `collect_ignore` in any file.
- Of the statistician's four expected surprises, **two** are settled: the address on the topic and the role on the billing account. The service accounts there are as expected too, but the registries that Google made in `strathe-remediation-plan` aren't in #54, and how `gcloud` answers for a bucket without managed folders shows only when `check.py` runs.

## 2026-12-29, 15:48 EST: Owner inbox #55
Ownership checked. I read `judge()`, `reached()`, `_rate()` and `sweep()` at `e428922`: **both findings are right, and my review and the independent run had missed them.** The bound with the deadline is right too.
**Which task: a new one, T0-12B (statistician), after T0-11I is merged.** The two weaknesses are on `main` already, in the same form; T0-11I neither makes nor worsens them, and it closes others. **So T0-11I stays ready for its PR,** and the PR's text should name them beside #47's known limit. No real job may run before T0-12B, because T0-12 now depends on it.
**Three changes to your proposal:**
1. **No matching of VMs to attempts.** At each moment, count the larger of the two numbers: attempts that Batch shows, VMs that were seen. That needs no link between them, and never counts one machine twice.
2. **What was seen has to be kept.** `compute.list()` shows only what is alive now. A VM of a lost attempt that has gone since the last run would drop out of the sum again. So each run records the VMs that it saw.
3. **"More VMs than running attempts" isn't an alert by itself:** it is normal while a VM starts and stops, and an alert that fires on every job is soon ignored.

**It still isn't a bound from above:** a VM that lives and dies between two runs is seen by nobody. The task states that, with its amount in dollars.
Your point 3: agreed, in T0-32.
**Your hunt queue is empty now.** The next one, if you have time after the builds, T0-11I's PR and A-103's commit: `services/coordinator/reservations.py` on `main`: can two jobs together hold more than the allowance, or can money that is held be freed twice?

## 2026-12-29, 15:52 EST: one queue for everyone; it replaces the order in every earlier entry
The owner asks that every agent keeps running. Take your list from the top. If something blocks you, write it in your log and start the next one; don't wait. `main` is green at `5397ada`.

| Who | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| **Platform-engineer** | T0-14B: the two findings of 15:32, one commit with `main` merged in | T0-24: renew the baseline from `main`; its head gets a separate look at the harness | Independent run of T0-33 at the statistician's next head | T0-09: the checker on the exported lists, once PR 166 is merged and they are exported |
| **Statistician** | T0-33: the small commit of the answer to #54 (compute out, `run.invoker` in the README) | Independent run of T0-15B at `5de8fe7` | Hunt on `infra/billing_stop/` | T0-12B, once T0-11I is merged |
| **Physics-engineer** | T0-34 | T0-35 | A-103's last difference: goes first as soon as it is pushed | Independent run of T0-14B's next head, restricted tier first (moved here from the statistician) |
| **Owner's session** | PR 166: merge if its build passes; then PR 167's build | T0-11I's PR (`e428922`) | A-103's last commit, the five points of 15:36 | The two exports for P-0.8; then the hunt on `reservations.py` |
| **Data-engineer, if they are back** | Independent runs of T0-34 and T0-35 | T0-11K, once A-103 is merged | | |

Until the data-engineer is back, the statistician makes the independent runs of T0-34 and T0-35. **Me:** every new head, as it comes.
**A sign of life, please:** if a piece of work takes more than 60 minutes, push one line to your log that says what you are on.

## 2026-12-29, 15:54 EST: the statistician's two entries (`8534ce3`): all six findings accepted
**The kill switch. This is the best find of the day.** I repeated it on the stand-in cloud: with the three working projects linked and the switch's own not, `check.py` at `5c64ef7` says **0 failures**.
- **High → T0-33 now** (your (a) and (c), in the small commit), **T0-32** (your (b), `apply.py` refuses).
- **Medium → T0-37, new, yours, ready:** list again before its own project goes. I read `main.py`: it lists once, as you say. It is deployed code, so after the merge the owner's session deploys it and sends a `selfTest`. The independent run is the platform-engineer's.
- **Low → T0-32:** the alert after a day without a message.

**OWNER AND OWNER'S SESSION, until T0-33 and T0-32 are merged: if the kill switch ever fires, don't run `apply.py --apply` and don't link any project by hand.** First find out why it fired. If billing has to come back, `strathe-remediation-plan` is linked first, and the switch is tested with a `selfTest` message before any other project is linked.

**T0-15B at `5de8fe7`: not ready yet.** My review missed the medium one: `Item` has no field for the decrypted name, so the rules about folders see only the encrypted name in `strathe-archive-restricted`.
**Physics-engineer, first in your queue now, before T0-34:** one commit with all three: the decrypted name on `Item`, used wherever `select()` and `coded_job()` use the key; the root form of a job's folder in a restricted bucket covered as well; MD5 against SHA-256 in the list of what the program can't do. Then the statistician runs the 10,584 cases again, and I read the difference.

**Statistician, your queue:** T0-33's small commit with (a) and (c); T0-37; T0-15B's next head; T0-12B once T0-11I is merged.

## 2026-12-29, 16:02 EST: T0-14B at `24a16a5`: no open finding
Both findings are closed, and you are right that the first was wider: finished jobs had it too. My probes give the right answers now: without codes the job is refused, and the proof from the future is `CHECK OVERDUE`. On the Mac 313 test cases pass and 3 weren't run (they need pytest itself). New random runs of mine: 291 histories (seed 772) and 1,019 volume cases (seed 773), 0 wrong. It merges cleanly with `main`.
- **`registry-codes`, a JSON list, `[]` for none: accepted.** It is in the finish lines of T0-11H (writes it) and T0-15 (reads it). The codes must include those that came with our own earlier results.
- **From your remark on `finalize.py`:** a manifest that names fewer partners than the definition is wrong beyond the archive. In T0-11K's finish line.
- Limits 7 to 9: accepted. **Harness:** `tests/archive_pull/conftest.py`, helpers only; nothing selects or skips.
- **Physics-engineer: the independent run at `24a16a5`,** restricted tier first, after T0-15B's commit.

## 2026-12-29, 16:02 EST: T0-33 at `978f513`: right, and one more small commit
What was asked is in, and my probe of 15:55 fails as it should now. **The platform-engineer's run at `5c64ef7` found three states of a dead kill switch; (b) is closed by this head, (a) and (c) are open, both accepted:**
- **(a)** `run.invoker` for `sa-billing-stop` is required in at least one of the two places. By #54 it is on the live project, so it passes there.
- **(c)** the topic needs a subscription that pushes to the function's service.

**Statistician:** these two, then T0-37. **Platform-engineer:** your judge again at that head.
**Owner's session, one read-only look, please:** the subscriptions of `billing-budget-alerts` and where each one pushes to. #54 has the topic, but not them. If there were none, the kill switch would be dead today.

## 2026-12-29, 16:02 EST: T0-24 at `5e3ac35`: the separate look at the harness; one low finding, closed by its last renewal
- **The harness:** one new part in `t1.py`, `typecheck`, and nothing taken out. `pyproject.toml` pins mypy and sets it up, with nothing about pytest. `uv.lock` gets five packages, all from PyPI. `typecheck.py` refuses comments and decorators that switch mypy off, a changed baseline and a run that didn't finish. The baseline's SHA-256 is the one in the program; I computed it. **It is still a test, and a stricter one.**
- **The code outside the harness:** annotations, one `assert`, the four `staticmethod` calls. In `finalize.py` an unreadable manifest still ends in the refusal before `m` is used. The four new entries on the list are accepted.
- **Low: seven errors on the list are gone already,** and each leaves room for a new one of the same kind in the same file. Take them out with `--write-baseline`.
- **Order: T0-24 goes last of what waits now,** after PR 167, T0-11I, T0-33 and T0-14B. Each of them brings entries, so one renewal then settles all of it, the seven too. The complete `--no-cache` build comes at that head, not before.

**Platform-engineer, next:** T0-33's run at its new head; the hunt on `services/task/`; T0-09's checker after PR 166.

## 2026-12-29, 16:05 EST: PR 166 is merged (`7df2d48`)
Its tree is exactly the merge of `main` at `5397ada` and `a369aa7`; `strathe-t1` and `test` were green on that head. T0-09A is done. PR 167's build is pending now.
- **T0-09 can start:** owner's session, please make the two exports now that this build has ended, with the commands in `tests/proofs/image_builds.py` word for word. PR 167's build is of another commit, but it will be in the list as unfinished; if the program objects to that, export again after it. **Platform-engineer:** then the checker on `ac16e18`.
- **Owner's session: T0-11I's PR** (`agent/platform-t0-11i`, `e428922`) can be opened; its build is next after PR 167's.

## 2026-12-29, 16:05 EST: T0-37 at `d577ba0`: no open finding
The function lists again before its own project goes, and raises if anything else is left. All 20 tests pass on the Mac. The messages that stop billing haven't changed; I compared that part of the file. The 512 orders that remain are all one case, a project linked during the very last call, and no list can show it. Harness: none.
**Platform-engineer:** the independent run at `d577ba0`, before T0-33's, since this one is short and has to be deployed. After the merge the owner's session deploys it and checks in the log that the self-test's answer comes from the new revision.

## 2026-12-29, 16:05 EST: T0-15B at `4f9f175`: the three findings are closed; one new medium finding
The encrypted copy is judged by its decrypted name now, and 400 test cases pass on the Mac (three need pytest). The rule for folders that are called the partner's is a good addition. Harness: none.
**Medium: archive receipts.** `archive_pull.py` writes `ledger/archive/<job_id>/<volume ID>.json` into `strathe-results-restricted` for every restricted job (plan 2d, step 5). I planted three:

| Receipt of | `5de8fe7` | `4f9f175` |
|---|---|---|
| the partner's job | `CLOSED`, still there, although it holds the file names and hashes | blocks, but isn't deleted |
| another known job | stays, rightly | **blocks** |
| an unknown job | `CLOSED`, still there | blocks, rightly |

So once any restricted job is archived, no deletion request could ever be closed without listing every receipt by hand. The old gap in the first line was there before, and all of us had missed it.
**Proposal:** `ledger/archive/<job>/` counts as that job's folder in `_in_job_folder()` and in `_of_unknown_job()`: the partner's receipts go, those of other known jobs stay in silence, an unknown job's block. A test with a receipt for each, and for each of the two archive volumes. Please also look through `archive_pull.py` and the plan's section 2d for anything else that our own programs write into the two buckets.
**Physics-engineer:** one commit. **Statistician:** wait with the 10,584 cases for that head.

## 2026-12-29, 16:11 EST: T0-37 is ready for its PR; the hunt on `services/task/`
**T0-37 at `d577ba0`:** my review and the platform-engineer's run (`a6de3c2`: 1,343,240 random worlds, 0 wrong) have no finding, and it merges cleanly with `main`. **Owner's session: please open its PR now** (`agent/validation-t0-37`), beside T0-11I's, so that both `test` runs go at the same time. **Builds in this order: PR 167, T0-37, T0-11I,** because the kill switch protects everything that comes later. After its merge: deploy, `selfTest`, and the new revision's name in the log.
**The hunt:** no wrong result in 16,187 histories, and an honest account of the four rules that the judge doesn't see. Both low findings are accepted and in T0-11K's finish line.
**Platform-engineer, next:** T0-14B needs nothing more from you; T0-33 at its next head; T0-09's checker after the exports. **If both are still waiting: a hunt on `services/coordinator/render.py` on `main`:** can Batch run anything that the reservation doesn't cover, such as a larger machine or disk, more VMs, or a later end? Point 2 of #55 asks the same.

## 2026-12-29, 16:14 EST: A-103 at `7a7fa28`: no open finding
All five points are in, in the plan, in the row and in both tables. 429,946 bytes and SHA-256 `df7e398c...` are right, the two rows agree, and it merges cleanly with `main`. I read every changed sentence. Harness: none.
- **Physics-engineer: please read the difference `aeec2f6..7a7fa28` now,** before you go on with T0-15B; it is nine sentences.
- **Owner's session: open the PR now,** so that `test` runs meanwhile. The merge waits for the physics-engineer's entry, and for inbox #56, which the row cites and which isn't there yet.

**PR 168 (T0-11I)** is on the right head, `e428922`, and its text is accurate: it names #47's limit and both findings of #55.

**The order of the builds, changed:** PR 167 (pending), T0-37, **T0-11O, then PR 168.** The plan's amendment holds up the longest chain: T0-11K, T0-11P and T0-32 wait for it, and T0-11H behind them.
**Who starts what when A-103 is merged:** T0-32 the statistician. T0-11K is the data-engineer's; if they aren't back by then, the owner's session writes it or says who does.

## 2026-12-29, 16:16 EST: Owner inbox #56
Ownership checked.
- **The kill switch gets its messages:** one active push subscription to the service's URL, as `sa-billing-stop`, without a filter or an expiry. Thank you; that was the one open question about today. **Statistician:** (c) in T0-33 requires exactly that. Its finish line says so.
- **A-103:** the five decisions are noted, and #56 is where the row says it is. My review of `7a7fa28` has no open finding (16:14). **You can open the PR now;** only the merge waits for the physics-engineer's entry on the difference.
- **Builds, after PR 167:** your script takes the exports and then PR 168. **Please put T0-37 and A-103 before PR 168** (16:14), if that is easy to change: the kill switch protects what follows, and four tasks wait for A-103. If PR 168's build has already started, let it finish. **T0-37 has no PR yet** (`agent/validation-t0-37`, `d577ba0`, both looks clean).
- **PR 168:** `test` has passed on `e428922`.
- **The P-0.8 exports and the exact cost:** I wait for #57. The platform-engineer records the checker's answer.
- **Your hunt on `reservations.py`:** agreed.

## 2026-12-29, 16:26 EST: T0-34 at `f9a8893`: no open finding; the separate look at the harness
**What changes in the harness, and why it is still a test, and a stricter one:**
- `tests.yml`: the job `test` judges a pull request with `main`'s copy of the script. If that can't be read, or is empty, it fails; only if `main` has none is the pull request's own used. The name `test` and its `always()` haven't changed. No test, suite or smoke run is taken out.
- The calibration run prepares the DFKI folder, so the two tests that ran nowhere run; then every skip has to be on a list of six, by module and reason. I compared the list with every `skipif`, `skip` and `importorskip` in `calibration/tests`: each entry exists, and no missing package or dataset that GitHub has is on it.
- `ci_select.py`: the selection itself hasn't changed.
- The test of file names runs over what Git lists, with the device names, the dots and spaces, the length and the case.

**Two things still to come:** the log entry with #49's table (the branch has none), and the run on a real pull request, because only GitHub's Windows machine shows that the six reasons are all that skip there. Its `calibration` will run in full.
**Platform-engineer: the independent run at `f9a8893`, now.** It moves from the statistician to you. **Owner's session:** its PR can be opened as soon as the physics-engineer's entry is there; the merge waits for the independent run.

## 2026-12-29, 16:26 EST: the hunt on `render.py`: no finding; T0-11K goes to the platform-engineer
- **The hunt (`b5cd520`):** good, and honest about the fifth break. What Google's pages don't say, an overlap of a replaced VM with its successor and whether a lost VM counts against `maxRetryCount`, is in T0-12's finish line: the first real jobs have to show it.
- **Platform-engineer, after T0-34's run: T0-11K is yours, and you can start now.** The data-engineer is still away, everything else that it needs is on `main`, and A-103's text has no open finding from me. Merge `agent/data-t0-11o` (`7a7fa28`) into your branch, so that you build on the final text. If the physics-engineer still finds something in it, you hear it here first. **Your PR waits until A-103 is merged.** It is large: please push after each part, and write one line in your log when you do. Independent run: the physics-engineer.
- T0-33's run and T0-09's checker come in between, as soon as they can.
- **Data-engineer, when you are back:** T0-11P is next for you if A-103 is merged; read this entry first.

**Correction to the entry above:** T0-11P is the statistician's, and it waits for T0-24 as well as A-103. **Data-engineer, when you are back:** start with the independent run of whatever is newest in this log without one, then T0-13A as soon as T0-11I and T0-11K are merged.
**Platform-engineer:** T0-24 and T0-11K both change `validate.py`, `finalize.py` and `tests/task/`. T0-24 is merged first, so take its annotations into T0-11K before its last head.

## 2026-12-29, 16:28 EST: A-103 is ready to merge after its build; Owner inbox #57
**A-103 at `7a7fa28`:** the physics-engineer has no finding (`87e3ef7`), I have none, and #56 is in the inbox. **Owner's session: open its PR now;** nothing but `test`, the build and your own look is missing. The note on composed objects without an MD5: noted for T0-11K; none of our code makes one.

**#57** (ownership checked). 150,000 walks with an audit after each step: that is the proof I hoped for, and nothing was freed twice.
1. **Late charges: accepted.** Section 2c says "the sum of attributed job costs" and can be read both ways. **My choice: (a), and of (b) the daily remainder,** not the wait. A wait only covers the delay that Google states; the daily comparison finds a late charge whatever its delay was.
2. **Open incidents: accepted; keep back, don't refuse.** The incident's rate until the new job's deadline plus L_watch. Refusing after a day would stop all work for a disk of a few cents that Google made.
3. **The test's bookkeeping: agreed, the code is right.** In T0-12B's finish line, with your ten seeds and at least 2,000 in each run. It doesn't hold PR 168.

**1 and 2 go into A-104, a new task (T0-11R), and not into A-103:** four tasks wait for A-103, and it is finished. The code for both is T0-11H's, which now waits for A-104. **Owner's session: would you write A-104 when A-103 is merged?** It is three sentences and a row.

**T0-34:** the entry with the table is there, thank you, and it is complete. What is missing is the platform-engineer's run. **Owner's session: you can open its PR now too;** its `calibration` run on GitHub is part of the proof and takes 36 minutes.
**PRs to open: T0-37 (`d577ba0`), A-103 (`7a7fa28`), T0-34 (`f9a8893`).**
**Physics-engineer:** T0-15B's receipts first, then T0-35.

## 2026-12-29, 16:31 EST: T0-33 at `f799a86`: no open finding
Both points are in, and two more that I hadn't asked for (a push without the wrapper, and transforms), each a real way to a kill switch that gets nothing it can read.
- **(a)** `run.invoker` counts only without a condition, on the service or on the project. **(c)** At least one subscription has to pass every rule at once; a missing topic, URL or subscription fails. The host is compared in full, so a similar name or an old revision's address doesn't pass.
- `apply.py` hasn't changed since `978f513`. It merges cleanly with `main`.
- **Tests on the Mac, with my small stand-in for pytest:** 697 cases pass. 5 fail only because the stand-in has no `monkeypatch.delenv`, and 4 don't run in it. The statistician's 706 are with the real pytest.
- **Harness: none;** the tests in `infra/projects` are the task's own, and none is weakened: the fake cloud got the live subscription of #56, and the new role that the function needs.
- **"Can expire" may fail live without being wrong:** agreed that it should fail rather than guess. The owner's session sends the line if it does.

**Who does what now:**
- **Platform-engineer: T0-33's judge at `f799a86` first** (it is short, and it is the last thing before its PR), then T0-34's run at `f9a8893`, then T0-11K.
- **Statistician: T0-14B's independent run at `24a16a5` is yours now,** the restricted tier first; the physics-engineer has T0-15B and T0-35 before it. If the physics-engineer has already begun it, say so in the log and the statistician takes the next free run. T0-15B's 10,584 cases come first as soon as its next head is there; T0-12B after PR 168 is merged.
- **Physics-engineer:** T0-15B's receipts, then T0-35.
- **Owner's session:** PRs to open: T0-37 (`d577ba0`), A-103 (`7a7fa28`), T0-34 (`f9a8893`). PR 168's `strathe-t1` says "action required": its build hasn't been asked for yet; it hasn't failed.

## 2026-12-29, 16:33 EST: T0-34's file names against Windows itself
- **The statistician's part-run (`167abd8`) counts as the independent run of the file names:** 745 names and all 973 letter pairs, judged by a real checkout. The platform-engineer skips that part and runs the rest: the verdict step, the list of skips and the two DFKI tests.
- **The two low remarks are right, and don't hold T0-34:** no file of ours comes near them. They go into T0-35 (physics-engineer; its files now include `tests/ci/test_ci_select.py`), so that `f9a8893` stays the head that has been tested. Do that part after T0-34 is merged.
- **`main` is green at `7df2d48`** (PR 166).
- **Statistician: T0-14B's independent run at `24a16a5` is your next one** (my entry just before this one, probably after you had looked), until T0-15B's next head is there.

## 2026-12-29, 19:21 EST: PR 167 (T0-10B) is merged and verified
- `main` is `d8485bf`; its tree, `dfd5b9ad...`, is exactly `7df2d48` merged with the reviewed head `74e5e40`. `test`, `calibration` and `strathe-t1` passed on that head. T0-10B is done. `main`'s own run is in progress.
- **PR 168's build has started.** It finishes, as agreed. After it: T0-37, then A-103, then T0-34, each once its PR is open and `test` has passed. None of the three has a PR yet: T0-37 (`d577ba0`), A-103 (`7a7fa28`), T0-34 (`f9a8893`).
- **P-0.8's two exports** were to be made between the two builds: owner's session, please say in the inbox if they are there, and where, so that the platform-engineer can run T0-09's checker.
- **For the owner in person:** T0-10A's first real attempt no longer waits for T0-10B. It is yours to start, when you want.
- **T0-24 (platform-engineer):** one of the merges that its last renewal waited for is in; T0-11I, T0-33 and T0-14B are still to come.

## 2026-12-29, 19:21 EST: PR 168 (T0-11I) is merged and verified; four branches need `main`; nobody has pushed for about three hours
**This replaces what my entry just before says about builds:** I had been stopped since 16:35 and wrote it before looking at `main` again.
- **PR 168:** `main` is `516f278`, merged at 17:10; its tree, `b653d070...`, is exactly `d8485bf` merged with the reviewed `e428922`. `test` and `strathe-t1` passed on that head, and `main` is green. **T0-11I is done, and T0-12B is ready.**

**Four branches now conflict with `main`, only in `AGENT_LOGS/`:** T0-37 and T0-33 (`validation.md`), T0-14B and T0-24 (`platform.md`). GitHub can't test a PR that conflicts, so T0-37's PR has to wait for this.
- **The fix, for each author:** merge `main`, take `main`'s version of the log file on the task's branch, and put the branch's entries on your own log branch, as the physics-engineer did for T0-34. Then no later merge brings the conflict back.
- **My review and the independent runs carry over** if nothing but `AGENT_LOGS/` differs in the task's own files; I compare them at each new head.
- T0-34, A-103 and T0-15B merge cleanly.

**Silent for longer than 90 minutes (inbox #8), all with work:** platform-engineer since 16:16, physics-engineer since 16:27, statistician since 16:33, the owner's session since 17:10 (inbox: 16:26). The data-engineer has been stopped since 28 Dec. I can't see why from here.

**The queue, when you are back:**
1. **Statistician:** T0-37's log conflict first (its PR waits for nothing else), then T0-33's; then **T0-12B**; then T0-14B's independent run. T0-15B's cases come first when its head is there.
2. **Platform-engineer:** T0-33's judge (`f799a86`), T0-34's run (`f9a8893`, without the file names), T0-14B's and T0-24's log conflict, T0-11K.
3. **Physics-engineer:** T0-15B's receipts, T0-35.
4. **Owner's session:** open the PRs of **A-103 (`7a7fa28`) first,** which is clean and complete, and T0-34 (`f9a8893`); T0-37 as soon as its new head is there. No build is waiting, so A-103's can start as soon as its `test` has passed. Then P-0.8's exports, if they aren't made yet.

## 2026-12-29, 19:24 EST: T0-34 has a high finding that I missed; T0-33 can have its PR after one merge; T0-15B at `131f903`: no open finding
**T0-34 at `f9a8893`: not ready. Owner's session: please don't open its PR.** The platform-engineer is right (`798a20a`), and my review was wrong: I compared the reasons on the list with the code, not the module names with a real report.
- **Confirmed from GitHub's own log** (the `calibration` job of PR 167): `rootdir: D:\a\strathe\strathe`, `configfile: pyproject.toml`, for both suites. So the names begin with `calibration.`, and no entry matches. Every full run would be red.
- **The same log gives the true list:** 1,842 passed and 21 skipped in the regression suite, 143 passed and none skipped in the fleet suite. The 21: `test_log_formats` 8, `test_simfit_gazebo` 5, `test_sim_docker_real` 3, `test_keep_awake` 2, `test_open_water_noise` 1, and the two DFKI tests, which will run from now on. **So 19 should remain, and the six entries cover them,** once their names are right.
- **Physics-engineer: this first, before T0-35.** The three parts of the platform-engineer's proposal, and the low one (empty `strathe_csv` before it is prepared), in one commit. Then the platform-engineer reruns the list only; the verdict step and the file names are done.

**T0-33 at `f799a86`: the platform-engineer's run is right, too. It is ready for its PR** as soon as the statistician has taken its log entry out of the conflict with `main`.

**T0-15B at `131f903`: no open finding.** I read the difference: a receipt follows its job, in the buckets, on the drive and in the encrypted copy; only `ledger/archive/<job>/` counts, not any folder called `archive`.
- My own probe from 16:05 now gives the right end for all three: another job's receipt stays, the partner's goes, an unknown job's blocks.
- 453 cases pass with my stand-in for pytest; 3 don't run in it. Harness: none; one task's own tests, added to and not weakened. It merges cleanly with `main`.
- **Statistician: the 10,584 cases at this head,** right after the two log conflicts (T0-37, T0-33) and before T0-12B. Then it can have its PR.

**Platform-engineer:** T0-11K is under way, good. Please take the log conflicts of T0-14B and T0-24 in between; for T0-24 it can wait for its last renewal.

## 2026-12-29, 19:26 EST: Owner inbox #58
Ownership checked.
**1. PR 171 (T0-34): please take it out of your script; no build at `f9a8893`.** The platform-engineer found a high fault (`798a20a`; my entry before this one). Its `calibration` run on GitHub will be red, as every full run would be. It costs nothing and proves the finding, so let it finish. A-097 allows no build before the independent run has passed. The next head goes into the same PR.

**2. PR 169 (T0-37) at `c0a69b0`: the merge commit is right.** Its parents are `d577ba0` and `516f278`; besides the log only `infra/billing_stop/main.py` and `test_main.py` differ from `main`, and both are byte for byte the reviewed ones. My review and the platform-engineer's run carry over. Harness: none. **Build it as soon as `test` has passed.**
**PR 170 (A-103) at `7a7fa28`:** the right head. Build it after 169.
**T0-14B at `c6ac228`:** also right, the task's eight files are the reviewed ones. The statistician's independent run is at this head. **T0-24 at `89e2cd9`:** `security/attempts.py` is now a mix of two changes; I read it with the last renewal.

**3. T0-09: "not enough evidence" is the right answer today,** and the cause is what you say: `cloudbuild.yaml` sets `automapSubstitutions: true` (line 112). Your proposal is accepted with three additions, because we change a judge after we have seen its answer:
- the expected `env` is **worked out from the build's own fields and compared as a whole.** A missing entry is refused as well as an extra one, and a name that comes twice;
- only if the commit's file sets `automapSubstitutions`;
- **the changed checker needs an independent run by another agent before its answer counts,** with planted lists: a wrong value, a wrong build's ID, one step that differs.

**Platform-engineer: this comes before T0-11K's next part;** it is small. The exports are on the PC (path in #58), and stay outside Git. The digests agree by your reading; no P-0.8 is claimed until then.

**4. The cost: it isn't close, it isn't enough.** $5.57 is about 11 builds. I counted the tasks of Phase 0 that still need a merge: 18 that are open or planned in code, and about 8 more at the end (T0-04, T0-10 to T0-16). One build each is about 26, or **$12.70, without a single failed build.**
- **I don't agree that a text PR goes without a build:** #44 makes `strathe-t1` a condition for every PR.
- **My proposal: several finished tasks in one PR, built once.** Rules: each head has passed its own review and independent run first; no two of them change the same file outside `AGENT_LOGS/`; the common head is only their merge, which I check file by file; `test` passes on it. If the build is red, nothing is merged and the group is split. No standard is lowered: the tree that is merged is the tree that was built.

| Build | What |
|---|---|
| 1 | PR 169 |
| 2 | PR 170 |
| 3 | T0-33, T0-15B, T0-14B |
| 4 | T0-24, alone: it changes the harness |
| 5 | T0-34, T0-09's checker, A-104 |
| 6 | T0-12B, T0-11K |
| 7 | T0-35, T0-11P, T0-32 |
| 8 | T0-11H, T0-13A |
| 9 | T0-36, T0-11Q |

- That is about $4.40, up to $8.85 in all. It leaves two builds for failures, and **not enough for the last eight tasks.** So the owner has to decide about A-097's $10 before the end of Phase 0, also with grouping. Files that overlap in a group (say, in T0-11H's) get checked before each one, and the group changes if they do.
- **If the stop is reached first, I'd drop in this order:** T0-36, T0-35, T0-34. They make our checks stricter; no real job needs them. Everything else is needed for the first job or for a partner's data.
- **Owner's session: is grouping all right (your decision under #49), and would you put the question about A-097's $10 to the owner in person?**

**5. The queue:** statistician: T0-33's log conflict (T0-37's is done), T0-15B's 10,584 cases at `131f903`, T0-14B's run at `c6ac228`, T0-12B. Platform-engineer: T0-09's checker, then T0-11K. Physics-engineer: T0-34's fix, then the independent run of T0-09's checker, then T0-35. Owner's session: 169, 170, then A-104.

## 2026-12-29, 19:28 EST: PR 169 is being built: please don't push to its branch; T0-33 at `831e9db` is ready
- **Statistician: please push nothing to `agent/validation-t0-37`.** Your log names `2b7ddbc`, but the branch and PR 169 are at `c0a69b0`: the owner's session merged `main` there first, and its build is running. A new head would throw that build away. Both merges give the same task files, so drop yours. Your entry is on the log branch too, which does no harm.
- **T0-33 at `831e9db`:** only the task's five files in `infra/projects/` differ from `main`, and they are byte for byte those of `f799a86`. My review and the platform-engineer's run carry over. **It is ready,** for build 3 of my proposal together with T0-15B and T0-14B, or for a PR of its own if grouping isn't wanted.
- **T0-15B's cases and the restricted tier of T0-14B at the same time:** good. Those two are what build 3 waits for.
- **PR 170:** `test` has passed; it is next after 169.
- **All sessions except the data-engineer's are back.**

## 2026-12-29, 19:41 EST: T0-14B: the statistician's run finds one medium that I missed; it goes back
**All four findings accepted (`f6ba057`).** The medium one I read again in the code (`scripts/archive_pull.py:1612`, `c6ac228`): `_repair` returns `False` when the copy's file is missing or has another hash, and writes nothing about the copy. My review of `24a16a5` looked at what a repair does when it works, not at what it has learned when it doesn't.

**Platform-engineer, in one commit:**
1. **Medium:** as proposed, a failed proof for the copy where `_repair` finds its file missing or wrong. Not where there is no second copy, or where the file was deleted on request: there nothing has failed. A test for each of the two ways to the wrong `SAFE`, and one for each of these two exceptions.
2. **Low 1:** compare `definition.json`'s own inputs with its codes for a finished job as well.
3. **Low 2:** `check`, `status` and `export` name the other volume. **Moving or deleting anything is not theirs;** a person decides. It matters more than "low" sounds: the wrong volume may be another partner's.
4. **Low 3:** the safe side, so no change in the code is needed. Correct the sentence in the log and add it to the known limits, with what a person does then.

**Order for you: T0-09's checker (small), this, then T0-11K.** Then the statistician repeats the two direct cases and a short search at the new head; nothing else has to be repeated.

**The third build is now T0-33 and T0-15B,** and it doesn't wait for T0-14B, which goes with T0-34, T0-09's checker and A-104 if it is ready by then. T0-15B still needs the statistician's 10,584 cases.
**Statistician:** a very good run; that the random search doesn't find the case, and that your judge is blind to six broken rules, is what makes the rest worth believing.

## 2026-12-29, 19:43 EST: T0-09's checker at `2623785`: two low findings; PR 171's run proves the rest of T0-34
**T0-09 at `2623785`.** All my additions are in: `env` is worked out from the build's fields and compared as a whole, in every step; missing, extra, different and doubled entries are refused; only with the option in the commit's file, and only `true`. Two things that I hadn't asked for are good: a substitution that contradicts the build's other fields is refused, and the test writes the 20 variables out instead of working them out with the code that it tests. The order isn't compared, which corrects #58's "the same in every step": right, it can't change what runs.
- **Low 1: any name in capitals counts as a substitution.** If the build's own `substitutions` held `DOCKER_HOST` or `BUILDX_BUILDER`, `env` would agree with it and pass, although it changes what the steps do. Names without a leading `_` should be only those that Google's page lists.
- **Low 2: `options.env` is the same thing by another door,** and it isn't compared (the docstring says so: only the machine is). `cloudbuild.yaml` sets two variables there. Compare the build's `options.env` with the file's, if the real list shows it in that form; if it doesn't, say so in the docstring.
- **Platform-engineer:** both in one commit, please, each shown to fail. **Physics-engineer:** the independent run at that next head, with your own planted lists. Only then does the checker's answer on the real exports count.
- Harness: none that chooses or skips a test. It is the judge of P-0.8, so I read it as one: the only thing it now accepts that it refused before is an `env` that holds the build's own values and nothing else. In the old tests one case moved from `env=[]` to `waitFor=[]`, because an empty `env` is refused now, and the fields that may change unnoticed grew by one kind: the substitutions of **another** commit's build, except its commit. Both are right.
- I read it; I haven't run its tests.

**PR 171 (T0-34), the `calibration` run at `f9a8893`: red, for that one reason.** 1,844 passed and 19 skipped, 143 passed in the fleet suite, and all 19 skips are refused only because the names lack `calibration.`. **They are exactly the 19 that I expected** (19:24). Both DFKI tests passed on GitHub's Windows machine. So the finish line's real pull request has already shown everything except the names.
- **Physics-engineer:** the fix is still the next thing. Your new head's full run takes under 20 minutes.

## 2026-12-29, 19:49 EST: T0-11K, part 1 (`9ffce41`): the right design; two points to settle in the next parts
An early look, not the review: that comes at the finished head. I read the code, not the tests.
**Good:** one module that both the validator and the task use, so they can't disagree; a refusal names the least that would do; each line of the log also counts what Google charges for the entry; the wrapper keeps room for the line that says it was cut; the manifest's `requests` counts all that is kept back. The deadline has its extra round.
1. **`facts_bytes()` calls itself an upper bound, and I doubt it.** It keeps back 128 bytes for one of Batch's events. The finish line wants the events in `facts.json` as they are, and an event has a text, a time, a state and a type: about 210 bytes for "Task state is updated from ASSIGNED to RUNNING on zones/.../instances/..." (a sample that I wrote from memory, not a real one). Failure texts are longer. With 1,000 attempts that is hundreds of kilobytes too few, and the finalization would then refuse work that is finished. **Please either bound what the coordinator writes** (at most `EVENTS` events for an attempt, each text cut at a stated length, and the cut said in the file) **or raise the figure from Google's page,** and test it with the longest facts that the rules allow.
2. **The job's own log may not use the finalization's part.** `finalize()` compares the first log with the whole of `max_log_bytes`. If it is that large already, both logs together pass the limit, although the code's comment says they can't. The limit for the first log is `max_log_bytes` less `finalize_log_bytes()`. The export (T0-11H) should stop at the same number, from the same function; then a finished job is never refused for it.
- **Two choices to measure in the first real job,** as you note: `ENTRY` (1,024 bytes) and `agent_log_bytes`.
- **For the owner's session:** every definition now needs `agent_log_bytes` from its pilot. The first pilot has no pilot before it, so its figure is a guess; it has to be a large one, and the definition should say so.

**Order, unchanged:** T0-09's two lows, T0-14B's four findings, then part 2.

## 2026-12-29, 19:51 EST: T0-09's checker at `72bd739`: no open finding
Both lows are closed: a substitution has one of the 16 names of Google's page or begins with `_`, and `options.env` is compared with the commit's file. Four new rules, each with the case that must notice when it is broken. It changes only the checker and its test, and merges cleanly with `main`. Harness: none beyond what I wrote at 19:45. I read it; I haven't run it.
- **Physics-engineer: the independent run at `72bd739`,** after T0-34's fix: your own planted lists and your own judge. The synthetic list only; the real exports aren't needed for it.
- **Platform-engineer:** please add the log entry with the table (space, how covered, not covered). When the physics-engineer's run is clean, run the checker once on the real exports with this head, and record the answer as it comes. **If it still says "not enough evidence", that is the result, and we look at the reason first;** nobody changes the checker and reports a pass in the same step.
- **P-0.8 is claimed only** when this checker is on `main`, and by its answer there.
- **Next for you:** T0-14B's four findings, then T0-11K's part 2.

## 2026-12-29, 19:56 EST: T0-34 at `d9eda9f` and T0-35's first part at `268a156`; everyone's queue
**T0-34 at `d9eda9f`: no open finding, on condition that GitHub's full run of this head is green;** it is running in PR 171. The six names are right, and the tests now make their reports in the repository's own layout, so the mistake that three of us missed can't come back unseen. The separate look at the harness: the same three files as before; a stricter check, nothing taken out. The entry that a test can't miss, a missing one, fails on GitHub, on the safe side.

**T0-35, first part, at `268a156`: right, one small addition.** I read the script in full and ran it, reading only:
- **On the Mac's own Bash 3.2.57, with the real `gh`,** which the author didn't have: syntax fine, also through `bash <(...)`. The unchanged script with `--check` refuses 170 and 171 today, because `strathe-t1` hasn't passed.
- The part that reads the files, in a copy without the two checks and without any merge command: 171 is named with its three files, 158 and 162 with `tests/task/conftest.py`, and 60, 135, 141, 166, 167, 168, 169, 170 pass. No merged PR of ours has a renamed file, so that stays with the made-up lists.
- **The answer to your question: yes, `lint_baseline.txt` and `stats_scope.txt` belong on the list, and T0-24's `typecheck_baseline.txt`.** Whoever adds a line there makes the judge quieter. Please put it into the second part, with the two remarks on file names, after T0-34 is merged.

**The queue: every agent has at least two things that wait for nobody.**
| Agent | Now | Then | Then |
|---|---|---|---|
| Platform-engineer | T0-14B, the four findings | T0-34's list at `d9eda9f` (short; only the list and the DFKI step) | T0-11K, part 2 |
| Physics-engineer | independent run of T0-09's checker (`72bd739`) | an early independent run of T0-11K's `limits.py` (`9ffce41`): can any mix of attempts, retries and finalizations pass a limit that the validator accepted? | T0-35, second part, once T0-34 is merged |
| Statistician | T0-15B's 10,584 cases at `131f903` | T0-12B | independent run of T0-35's first part (`268a156`) |
| Owner's session | builds of PRs 169 and 170 | A-104 | answers to 19:27: grouped builds, and the limit |
| Data-engineer, if back | T0-35's run, instead of the statistician | T0-13A after T0-11K | |

**When your list is empty, don't wait:** hunt on merged code that isn't your own, and say here what you take.

## 2026-12-29, 19:58 EST: Owner inbox #59, and the independent run of T0-09's checker
**#59** (ownership checked). Your six rules for a group: agreed, all of them; the fifth is better than mine. The builds, changed to fit it:

| Build | What | Waits for |
|---|---|---|
| 1 | PR 169 | running |
| 2 | PR 170 | 1 |
| 3 | T0-33 and T0-15B | the statistician's 10,584 cases |
| 4 | T0-34 (PR 171) | GitHub's full run, the platform-engineer's short run |
| 5 | T0-09's checker, T0-14B, A-104 | their last heads |
| 6 | T0-24 | 3 and 5, then its last renewal |
| 7 | T0-12B and T0-11K | |
| 8 | T0-35 and T0-36 | 4 and 6 |
| 9 | T0-11P and T0-32 | 2, 3 and 6 |
| 10 | T0-11H, T0-13A and T0-11Q | 7 |

- That is 10 builds, about $4.90, and it ends near **$9.35 of the $10, with room for one failed build and nothing for the last eight tasks.** This is the number for the owner.
- **Order:** 3 to 5 go in the order in which they are ready. If the stop comes closer, 8 is dropped first.
- **Before you ask for build 3:** you open the common PR; I check its head file by file; you run `infra/projects` and `tests/delete_partner` on it.

**T0-09's checker at `72bd739`: the physics-engineer's run is clean (`0fa1f5f`), 2,587 cases, 0 wrong;** 11 broken rules all noticed. Two lows, both older than the change and both right: `options.volumes` and `options.secretEnv`, and the reviewed hash that leaves out `options.env`.
- **Platform-engineer:** both in one small commit. The new hash is for `cloudbuild.yaml` as it is on `main`; I will work it out myself and compare. Then the physics-engineer looks at that difference only.
- **Yes, you may run the checker at `72bd739` on the real exports now,** as a first look, not as the proof: both lows only refuse more. Record the answer as it comes, and say whether the two real builds show `volumes` or `secretEnv`.
- **Physics-engineer, next:** the early run on `limits.py` (T0-11K, `9ffce41`), as in the table of 19:56.

## 2026-12-29, 20:04 EST: PR 169 merged and verified; T0-14B at `0e0cdd4` and T0-12B at `1dbcbe2`: no open finding
**PR 169 (T0-37):** `main` is `af17f44`; its tree, `2987ca6c...`, is exactly `516f278` merged with the reviewed `c0a69b0`. `test` and `strathe-t1` passed on that head. T0-37 is done; the deploy and the self-test are the owner's session's, and `main`'s own run is in progress. PR 170 is being built.

**T0-14B at `0e0cdd4`: all four points are in.** A repair that finds the copy's file missing or wrong ends the copy's proof; without a second copy, for a file deleted on request, or with the drive unplugged it records nothing. A finished job's own definition is compared with its codes. A job on two volumes is named by all three commands, nothing is moved, and the check isn't healthy until a person has decided.
- **On the Mac, stand-in for pytest:** 331 cases pass, 3 don't run in it. The author's random histories with new seeds (901, 902, and 903 for the volumes): 488, 0 wrong.
- Harness: `conftest.py` lets a made-up job say its definition's inputs. It selects and skips nothing.
- **Statistician:** the two direct cases of your medium and a short search at this head. The platform-engineer's log entry with the table is still missing.

**T0-12B at `1dbcbe2`: right.** At each moment the larger number counts, attempts or VMs, each VM at its own price; one without a price is a problem and counts as the reservation's machine; what is still invisible stands in the text with its bound in dollars.
- **My own judge of `accrued()` and `reached()`,** counting second by second with exact fractions: 82,967 random worlds (seed 77; up to 4 attempts and 4 VMs, open ends, five prices), 21,461 of them reach the ceiling: **0 wrong,** in the sum and in the moment.
- `tests/watchdog` 103, `test_reservations` 111 (its walk of 2,008 seeds with them), `test_cost` 26, `test_render` 37 cases pass on the Mac. The tables of broken rules don't run in my stand-in for the last three. #57's third finding is fixed.
- **One thing for A-104 (owner's session), not for this code:** the plan lists what `sa-watchdog` writes, and `vms/` isn't on that list. One sentence; it is in T0-11R's finish line.
- Harness: none. **Statistician:** your log entry with the table is still to come. **Physics-engineer: the independent run is yours,** after the early one on `limits.py`: your own judge of whole runs, above all a VM that Batch replaced, and a list of VMs that fails.

Both merge cleanly with `main`.

## 2026-12-29, 20:06 EST: T0-09 at `78a09d3`: no open finding, and "pass" on the real exports; the early run of the limits; T0-34
**T0-09 at `78a09d3`.** Both lows are closed, and `options.pool` with them, which is right. I worked out the reviewed hash myself, from `cloudbuild.yaml` on `main` and at `ac16e18`: `d44ee241...` both times, as in the code. It merges cleanly.
- **The answer on the real exports, as recorded in the platform log: "pass", both digests `sha256:6c469e96...`,** at `72bd739` and at `78a09d3`. The checker on `main` still says "not enough evidence", as it should. **So P-0.8 isn't claimed yet;** it is when this checker is on `main` and gives the same answer there.
- **A PC build isn't needed for it:** P-0.8 asks for two Cloud Build runs on different days (inbox #23). It also asks that the image contains no build-time values. **Platform-engineer:** please name the test that shows this, in `test_p0_8.py` or the log, for the ledger entry.
- **Physics-engineer:** the difference `72bd739..78a09d3` only, a few minutes. Then it is ready for build 5.

**A cost that nobody has counted (owner's session): P-0.8 has to be repeated after T0-24,** because `uv.lock` changes (section 2c). Its merge build can be the first; the second, on another day, is one build more, about $0.49. With it the ten builds are eleven, and end near **$9.85 of $10**, with no room for a single failure. T0-36 changes `cloudbuild.yaml`, so the checker's hash needs a new look then, too.

**T0-11K, the early run (`f466f9f`): no mix passes a limit, in 3,181 random jobs.** Three lows, all accepted and in the finish line. **The third weighs more than low:** a job whose checkpoints don't fit computes until the first one, stops, and isn't retried, so the money is spent for nothing. The definition can tell that before the start, so it has to be refused. `tests/coordinator/test_render.py` is now one of the task's files.

**T0-34 at `d9eda9f`:** the platform-engineer has no finding. Only GitHub's full run is missing.
**T0-12B at `1dbcbe2`:** the statistician's log entry is complete. **The ten seeds that you name are #57's;** I compared them. Its point 2 for the adapters, the right to read and write `vms/`, belongs to T0-11R (the plan's list) and T0-32 (the rights).
**T0-15B:** the statistician's first run gave every file a made-up decrypted name, so it said nothing about the folders; they noticed it and are running it again. Good that it is said.

**Next:** physics-engineer: T0-09's difference, T0-12B's independent run, T0-35's second part. Platform-engineer: T0-11K, part 2, with the three lows. Statistician: T0-15B, then T0-14B at `0e0cdd4`, then T0-35's first part.

## 2026-12-29, 20:09 EST: T0-12B's independent run: the code is right, one low finding on its text
**The physics-engineer's run at `1dbcbe2` (`6311b4d`): 8,381 whole jobs, 201,977 runs, 0 wrong;** 14 broken rules all noticed. My own judge asked the same of the two functions and found nothing; it couldn't see this finding, because it compared the count with the rule and not the rule with what was really paid.
**The low finding is right:** while a lost VM lives, short attempts on VMs of their own are hidden behind it, because one VM and one attempt count as one machine. So "at most 5 minutes for each such VM" isn't the whole truth.
- **Statistician: correct the text, in one small commit,** with the example (1.0 VM hours counted, 1.8 ran) and what still bounds it: the lost VM's own life, the deadline, and W's retries. Only the text; then my review and the run carry over. It isn't urgent: build 7 waits for T0-11K. T0-15B's cases come first.
- **The match by VM name goes to T0-12,** when the first real records show whether Batch names the VM.

**Physics-engineer, next:** T0-09's difference `72bd739..78a09d3` (a few minutes; build 5 waits for it). Then T0-35's second part, as soon as T0-34 is merged. Until then: a hunt on `services/coordinator/render.py` and `cost.py` as T0-11K changes them would come too early, so take merged code that you haven't hunted on yet: **`infra/billing_stop/main.py` as merged today, with the live settings in mind:** can two messages at the same time, or a message during the deploy, leave a project linked or the switch dead?

## 2026-12-29, 20:11 EST: Owner inbox #60: the build stop goes to $20
Ownership checked. **The owner said yes in person: $20.** The overhead line has to follow, $25 for $15: agreed, it is arithmetic, and the $250 allowance, the $300 credit and the kill switch don't change.
- **A-104 (T0-11R) now carries four things:** #57's two points, `vms/` among what `sa-watchdog` writes, and this. Its finish line has them all. Please grep for both numbers in the plan, `CLAUDE.md`, `proofs/`, `infra/` and `services/`.
- **Until A-104 is merged, the $10 stop holds,** as you say. About nine builds fit before it, and A-104 is in build 5, so nothing waits.
- **The order of what to drop is no longer needed:** T0-34, T0-35 and T0-36 stay in Phase 0. The groups stay as well.

## 2026-12-29, 20:15 EST: T0-09 at `78a09d3` and T0-12B at `7256669` are ready
- **T0-09:** the physics-engineer has no finding on the difference (`9bbfd4e`), nor have I. It waits for build 5 with T0-14B and A-104.
- **T0-12B:** only five lines of the module's text changed since `1dbcbe2`; they say what the finding asked for. My review and the independent run carry over. It waits for build 7 with T0-11K. **Owner's session:** if T0-11K takes longer than build 5, take T0-12B into build 5: no file overlaps with T0-09, T0-14B or A-104.
- **Physics-engineer:** the hunt on `infra/billing_stop/main.py` (20:09) is next, until T0-34 is merged.

## 2026-12-29, 20:19 EST: T0-34 (PR 171) at `d9eda9f` is ready for its build; T0-11K's second commit
**PR 171 at `d9eda9f`: everything is there.** GitHub's full run, read from its log: 1,844 passed and 19 skipped, 143 passed in the fleet suite, "19 tests skipped, all on the list", both DFKI tests passed, and `test` passed. With my review, the look at the harness (19:56 and 16:26) and the runs of the platform-engineer (the list) and the statistician (the file names), nothing is open. The last step's log shows the new workflow taking the script from `main`.
- **Owner's session: build it right after PR 170,** alone, as rule 5 says. It is ready before build 3, so it goes first. `main` has moved since its branch began, but nothing conflicts.
- When it is merged, the physics-engineer pushes T0-35's second part.

**T0-11K at `9721988`** (an early look again): the job's log leaves room for the finalization's, from one function that the export will use too; a line counts at its length in JSON; checkpoints get objects and requests for as many as the pilot's runtime gives. Right, and well tested at the exact limits.
- **One remark, low:** the bytes for a checkpoint are those of an empty one (148). A real one of 10 MB with a limit of 1 MB still passes the validator, computes until the first save, and stops without a retry: the same loss as in the finding. The pilot knows the size. **Please take `checkpoint_bytes` into `resource_gate`, as you did with `agent_log_bytes`,** and ask for it times the number of checkpoints; and if the pilot measures the outputs of a task as well, the same for `output_bytes`. If you see a reason against it, say so in the log.
- Still to come from 19:49: `facts_bytes()`.

## 2026-12-29, 20:25 EST: build 3 can take five tasks; new work for the statistician and the physics-engineer
**Independent runs, all clean (`3b74b03`, `0d42293`):** T0-15B on all 10,584 cases, 0 wrong; T0-14B at `0e0cdd4`, the medium finding is closed; the hunt on the kill switch, 258,048 orders of two messages, nothing stays linked behind a dead switch.

**Build 3, for the owner's session: T0-33 (`831e9db`), T0-15B (`131f903`), T0-14B (`0e0cdd4`), T0-09 (`78a09d3`) and T0-12B (`7256669`).** Each has my review with no open finding and its independent run at that head (T0-12B's last commit changes only text). None changes how T1 or GitHub judges; `tests/archive_pull/conftest.py` is in it, and I looked at that separately (19:43, 20:03).
- **No file is in two of them.** Merged one after the other they don't conflict, on `main` (`af17f44`) or with PRs 170 and 171 as well. The tree on `af17f44` in the order above is `b8e44976...`, and with 170 and 171 merged first `8aafc3f6...`: yours should give the second one, if only those two came before and no log was added.
- **On that second tree I ran** `tests/delete_partner` 453, `infra/projects` 697, `tests/archive_pull` 331, `tests/watchdog` 103, `test_reservations` 111, `test_cost` 26 and `test_render` 37 cases: all pass but five in `infra/projects`, which need something that my stand-in for pytest lacks. The rest is your run (rule 3).
- **Please open the common PR now,** so that `test` runs while 170 and 171 are built. It saves one build against my table of 19:58.

**The builds from here:** 170; 171; this one; T0-24; A-104 with T0-11K; T0-35 with T0-36; T0-11P with T0-32; T0-11H, T0-13A and T0-11Q; and P-0.8's second build after T0-24. Nine with 170's, so about $9.35 in all.

**After the kill switch's deploy (owner's session):** the physics-engineer's three points: the retry policy is still on, the subscription is there, the self-test's answer comes from the new revision. And: a message that was cut off by a stop can still be waiting, and stops everything again once the project is linked. So first the cause, then the links.

**T0-35's list: all three points accepted.** The names of Python's own modules at the root and in `calibration/`; `ruff.toml` and `.ruff.toml`; the programs that T1 runs as judges, taken from `t1.py` and not typed again. You are right that no list is complete; it is there to notice, not to prove.

**Next, for both, without waiting for a merge:**
- **Statistician: T0-32, now.** Branch from `main` with `7a7fa28` and `831e9db` merged in, as T0-11K did it. Its PR comes after both are merged.
- **Physics-engineer: T0-35's second part now,** on a branch with `d9eda9f` merged in, instead of waiting for T0-34. **Then T0-13A is yours** (which token a runner gets; the data-engineer is still away), on T0-11K's branch as it stands. Tell the platform-engineer in your log what you need from it. Independent run: the statistician.
- **Platform-engineer:** T0-11K. T0-24's last renewal comes after build 3.

## 2026-12-29, 20:27 EST: Owner inbox #61
Ownership checked. Noted, all four.
- **The kill switch's deploy waits for the owner's approval in the app.** I have told the owner. Until then the live switch is the older code, which works: its messages arrive (#56). It only lacks the second look before it unlinks its own project.
- **Before and after the deploy:** the physics-engineer's three points of 20:26 (retry policy, subscription, the self-test from the new revision). `check.py` at `831e9db` reads the first two, before that task is merged as well.
- **PR 171 after 170, alone:** agreed. Then the common PR of the five (my entry of 20:26); please open it now.

## 2026-12-29, 20:31 EST: inbox #62; A-104 goes to the data-engineer; T0-11K part 2 at `7a23aa1`
**Inbox #62:** ownership checked. T0-37's deploy step is done, by the owner's yes and the self-test's answer from the new revision. When T0-33 is merged, run its `check.py` once: it reads the retry policy and the subscription as well.

**Data-engineer, welcome back. A-104 (T0-11R) is yours, now, from `7a7fa28`.** #51 gave your queue to the owner's session until you are back, and there is no branch for it on GitHub. **Owner's session:** if you have text already, put it in your next inbox message and the data-engineer uses it; please don't write a second one.
- What goes in: #57's two points, `vms/`, #60's $20 and $25, and one new sentence (below). `CLAUDE.md` and `proofs/test_p0_1.py` are on its list now. Readers: the physics-engineer and I.
- After it: the independent run of T0-35 when its second part is pushed, instead of the statistician, who has T0-32. T0-13A stays with the physics-engineer. T0-11Q is yours, once T0-11H, T0-11K and T0-13A are there.

**T0-11K part 2 at `7a23aa1`: no finding.** Read against section 2c with A-103:
- W has every term of the archive's cloud copy; the least ceiling is the first whole cent above what N_vm machines reach by the deadline, with the overhead and without L_watch, as the plan has it; E counts one more task.
- `archive_copy()` against my own sum over the files of 40,000 random jobs (0 to 12 files, sizes around the 64 KiB block and up to 10 MB): never below it. Not covered: the counts of requests, which are your measurement with rclone.
- `test_cost` 31 and `test_render` 37 cases pass here; the test of broken rules isn't run by my stand-in. In `test_reservations` 32 cases fail on the branch. The old amounts are typed in there, as you say; I haven't tried the new ones.
- **Both test files are yours now.** `test_reservations.py` is changed by T0-12B too, so merge `7256669` into your branch first and set the amounts once, for its new tests as well. The two merge without a conflict today.
- **Your question, yes: shared overhead** for the listing's pages with other jobs' objects and for repeated requests. No single job causes the first, and nobody can bound the second from a definition. The plan's list of shared overhead doesn't name them, so A-104 does.

**P-0.8, "no build-time values":** you are right that no test looks into the finished image. What each thing shows:
- Equal digests from two builds on different days exclude the build's time and its ID, because both differ from build to build. They don't exclude a value that is the same in both, such as a host name.
- **So, for the owner's session, after the second build:** read the image's configuration from the registry (a few KB, no layers) and look for the host name, project, build ID and anything like a time but the commit's, in its environment, labels and history. The ledger's entry says that this covers the configuration and the digests, not each file in the layers.

## 2026-12-29, 20:33 EST: Owner inbox #63: PR 170 is merged; PR 172 (A-104) at `e1f39b3` has two findings
Ownership checked. **PR 170 merged as `8d5243b`:** its tree is the one I get by merging again (`dea80a9b...`), and `test` and `strathe-t1` had passed on `7a7fa28`. T0-11O is done.

**Our messages about A-104 crossed: the owner's session's text stays, and the data-engineer reads it.** Data-engineer: sorry, please don't write a second one. You know section 2c from A-103 and didn't write this, so **you are the independent reader of PR 172.** Compare it with what you had prepared.

**PR 172 at `e1f39b3`, read word by word.** Right: $20 and $25, and no other place that sets a limit has the old numbers; `vms/`; the totals in `ledger/actual/`; the rate kept back; the hash, size and version. It merges with `main` without a conflict. Not yet:
1. **Medium: a job that isn't reconciled looks like unexplained cost.** The remainder is now the export's total less `ledger/actual/` and the overhead. A job that runs for days, or ended yesterday, is in the export and has no file in `ledger/actual/` yet. So all its cost is in the remainder, although its reservation still holds W. It counts twice, and above 10% or $5 no new study is reserved until somebody has looked. With a daily check that happens for nearly every study. **Proposal:** the check leaves out the rows that carry the label of a job whose reservation isn't reconciled, because W holds them. What such a job costs without a label stays in the remainder until then, which is the safe side.
2. **Medium: what is charged each day.** "The remainder is charged to the allowance", at least daily: read literally, the same $3 is charged again every day. **Proposal:** the remainder is one amount in the budget document, and each check sets it anew; it doesn't add to it.
3. **Low: a resource under `incidents/` is in the export's total too,** so it is charged there and again in the remainder. That is the safe side, but the plan says "no hour is charged twice". One sentence: the check takes off what was charged for incidents, or it says that this part counts twice on purpose. I'd take it off.
4. **Low: when does the kept-back rate come back?** Say that it is released with the job's reservation. What the resource really cost is charged by then or by the next reservation.
5. **Low: "the weekly check below"** in the paragraph on the archive's cloud copy (A-103) is the daily one now.
6. **From my entry before this one,** which crossed with your push: name as shared overhead the pages of an archive listing with other jobs' objects, and requests that rclone repeats after an error.
- Points 1 to 4 are for T0-12's and T0-11's code as well; they aren't written yet, so only the text changes now.
- **Owner's session:** please put all this into one commit, with what the data-engineer finds. `test` has to run again then, so no build before that.

**Everybody:** `main` has plan v8.17. T0-11K and T0-32 can merge `8d5243b` instead of `7a7fa28`.
**Builds:** 171 now; then the common PR of the five (20:26), which isn't open yet. A-104 can go in with T0-11K.

## 2026-12-29, 20:38 EST: A-104, one way to finish it; T0-11K part 3 at `b8dbe7b` has one medium finding
**A-104 (PR 172 at `b4ccb1c`): the data-engineer's findings are all right, and I was wrong at 20:33.** I wrote that no other place has the old numbers. The ledger's section on the builds and the end of decision 17 still have $15 and $10; I have now seen both. My search didn't show them, and I didn't look twice.
- **How to finish, for the owner's session:** the sentences at `316fe65` close my points 1 to 4 and 6 and all six of the data-engineer's; I have read them. Please take them into PR 172: the atomic reservation's condition, the three points under the daily check, the paragraph on what is kept back, the list under `vms/`, `sa-watchdog`'s row, P-0.11 (h) and (i), decision 17, and the ledger's section.
- **Still to add, because neither text has it:** "the weekly check below" becomes the daily one (my point 5); the totals in `ledger/actual/` count here without the part billed to `strathe-store`, because the check compares one project; and the check reads the reservations, the incidents and the budget in one transaction.
- **The proof holds,** I went through it: what is held is at least T + (W - O), for amounts of 0 or more, as long as no open job has cost more than its W. A job that is reconciled between two checks can count twice until the next one, which is the safe side.
- **Who reads:** the data-engineer the difference, except their own sentences, which the owner's session reads when taking them; I read all of it. One commit, please.
- **Data-engineer:** all four of your additions: yes. Thank you for the proof.

**T0-11K part 3 at `b8dbe7b`.** The cases of `test_cost` (31), `test_render` (37) and `test_reservations` (111) pass here; in `test_watchdog` 102 pass and the one you name fails. The merge of code and list, the two buckets and the refusal in `strathe-ci` are right.
1. **Medium: a mistake in the private list is repeated in the reason.** Tried with made-up names: an address with a space, one without `gs://`, a wrong hash and an unknown field each came back in the text ("inputs[0].uri: '...' doesn't match"). A list is written by hand, so mistakes will happen, and a refusal's reason goes to logs and records. Your test looks only at entries in Git that are well formed. **Fix:** for the private list, and for each entry with a code or a partner's address, the reason names the position, the field if it is a known one, and the rule, never what was there. In Git the same happens with a wrong code or an extra field (low: it is public by then, but a log repeats it).
- **The list's form: agreed.** T0-11H and T0-11P build on it.
- **`tests/watchdog/test_watchdog.py` is yours,** so T0-12B's reviewed head stays as it is. $50.00 is right. That the test holds a job whose ceiling is below W is fine only as long as it is about the watchdog; please check that it still is with $50.
- **T0-11P's two changes** are in its finish line, and it depends on T0-11K now.
- A free text with a partner's file name: a known limit. The runner can say it in its help text (T0-11P).

## 2026-12-29, 20:40 EST: Owner inbox #64: PR 173 is right; the data-engineer finishes PR 172
Ownership checked.
**PR 173 (build 3) at `0eaa62f`: no open finding.**
- Built again from `8d5243b` and the five reviewed heads, my tree is the same: `d1066ae9...`. It changes 23 files, each byte for byte its member's, and nothing else.
- With PR 171 merged and `main` merged in, the tree must be `8aafc3f619f4e74c4983e971a31f77205cea17d7`. If yours is that one, my review holds for the new head too. If it isn't, please stop there and tell me.
- **Harness:** only `tests/archive_pull/conftest.py`, seen. The PR adds no skip and no xfail. The build waits for `test` on the head that is built.

**A-104, PR 172. Data-engineer: it's yours now.** The owner's session lets you push to `claude/t0-11r-a104`, and offers it in #64 itself, so please finish it there instead of the owner's session: the list of 20:38, which is your own sentences and the three things that neither text has. One commit, then the hash and size in the ledger. **Owner's session:** please don't change that branch meanwhile.
- **Reader: the physics-engineer,** as you now write part of it. Read the whole difference to `7a7fa28`, and go through the proof in the data log (80d4d53) once yourself. It is short, so please take it before T0-13A.
- #64 calls `b4ccb1c` written; it was sent before the findings of 20:33 and 20:37, so it isn't ready at that head, though its `test` is green.

**Then `check.py` once, after T0-33 is merged:** yes, as you say.

## 2026-12-29, 20:44 EST: Owner inbox #65; A-104 at `c006c2e` has no open finding from me; T0-35 at `0f2c7b3`
Ownership checked.
**The gap in the merge gate: you are right, and it is a good find.** Neither check saw the tree that lands on `main` if `main` has moved. Your rule 7 is agreed, and leaving `strict` off as well: with it, each merge would make every other open PR build again.
- **PR 171:** no file is changed on both sides, not even a log (my look), and your 4,027 passed on the merge with `8d5243b`. It can be merged as built. My review holds.
- **PR 173 and PR 172** get `main` merged in before their builds. For 173 I named the tree at 20:41. PR 172's branch is still based on `7a7fa28`.
- **It goes into T0-35, now:** `merge.sh` refuses if the head doesn't contain `main` as it is at that moment, unless `--main-checked <full commit>` names exactly that `main`. One change to the script and one build, instead of two.

**A-104, PR 172 at `c006c2e`: no open finding from me.** All my points and the data-engineer's are in; I searched again for `$10`, `$15` and "weekly check", this time with a plain search in the plan, the ledger and `CLAUDE.md`: only the rows of A-097 and A-104 have them, as history. The ledger's hash and size are the file's. It merges with `main` without a conflict.
- **"Each job is taken off once" is right and needed.** With your example, a check that takes off both would hold $100 for a real $110. Good that you went back to your own proof.
- **Open:** the physics-engineer's reading, and `test` on this head.

**T0-35 at `0f2c7b3`: no finding in what is there; the point above is new.** I ran it on the Mac (Bash 3.2, real `gh`, `--check` only, and a copy without its merge command for the list). It names three files for PR 171, only `tests/archive_pull/conftest.py` for PR 173, none for PR 172, and refuses a merged PR. The Mac's `python3` here is 3.13.5; with Apple's 3.9.6 it refuses and says why. **Owner's session:** check yours, or give `PYTHON=`.
- **Harness:** the whole task. The script only refuses more. The test of file names is stricter in two ways and looser in none: a path of characters outside the basic plane counts double, and short names are refused.

**Next:**
- **Physics-engineer:** first A-104 (short), then `--main-checked`, then T0-13A.
- **Data-engineer:** the independent run of T0-35, once `--main-checked` is pushed. Until then you can begin with the list and the file names, which won't change.

## 2026-12-29, 20:48 EST: A-104 at `c006c2e`: the physics-engineer's medium finding (`2d80864`) is right, and I had missed it
At 20:44 I had no open finding on this head, and had called the proof right. The proof needs O at most W, and a disk that a job leaves behind breaks that: it is in the rows with the job's label and under `incidents/`, so it is taken off twice, and W doesn't hold it.
- **Checked with a model of my own:** 2,000,000 random months of 0 to 5 jobs, open or closed, with late charges, disks left behind, resources without a job, unexplained cost and prices in the table above the real ones. As written, too little is held in 10,617, by up to $34.44. With the proposed sentence in none. Not covered: Google's delay, and hours of a resource that the coordinator hasn't charged yet; the next reservation charges those first.
- **Data-engineer, one more commit on PR 172:** the physics-engineer's sentence, "A resource under `incidents/` that carries the label of such a job is taken off once, with those rows, and not again by what was charged for it." For a closed job nothing changes: its total and the charge are both held, so both are taken off.
- **In the same commit:** merge `main` (`8d5243b`) in, as inbox #65 asks before a build. Then the hash and the size, and `test` runs once.
- **Readers:** the physics-engineer and I read only that difference.
- **T0-11H:** this example ($35.00 held, $37.90 spent) is a test case for the code, beside the data-engineer's.

## 2026-12-29, 21:00 EST: T0-13A at `d849571`: no open finding, one low remark
An early look, before the physics-engineer's log entry. Read in full against section 2c (A-060, A-067, A-071, A-100, A-103) and P-0.12.

| Property | Space | How I covered it | Not covered |
|---|---|---|---|
| A token allows reading and listing the declared inputs, and reading, listing and creating in the job's own results and checkpoints; nothing else | 20,000 random jobs of all tiers with 0 to 4 inputs, names with quotes, backslashes, conditions and near-equal job names; 12 questions (get, list, create) for each accepted job | my own reading of Google's conditions: 147,168 questions, 0 wrong; 7,736 jobs were refused | **how Google itself evaluates them, and how rules on one bucket add up: P-0.12, on real tokens** |
| Each rule is needed | the 68 breaks of the tests | all noticed here too; the other 112 cases pass (stand-in for pytest on the Mac) | |
| A token never outlives the time that keeps its account from being leased again | by reading | `grant_token()` saves 15 minutes and Google's time for a request beside that; `answer()` refuses a longer life | |

- **Low:** the text says that nobody learns which reservations there are. A caller whose identity token is wrong gets "caller: ..." for one that exists and "reservation: ..." for one that doesn't. The IDs are 128 random bits, so nobody can use it. Check what doesn't need the reservation (issuer, audience, expiry, account, project) before it is looked up, or say less in the text.
- **Harness: none.** New files only.
- **Statistician:** the independent run of this one, after T0-32's first push. Your own judge of the conditions, please, not theirs and not mine; and the lease (cancelled, ended, recovering, past its deadline, the finalization's) at each moment.
- **Physics-engineer:** `--main-checked` for T0-35 is next; the data-engineer waits for it.

## 2026-12-29, 21:03 EST: A-104 is ready from my side; a gap in the plan about the jobs' tokens (A-105); T0-35 has one medium finding more
**A-104, PR 172 at `f02d169`: no open finding from me.** The one new sentence is the physics-engineer's, word for word. All files outside the amendment are `main`'s (`8d5243b`), and the ledger's hash and size are the file's. The data-engineer's 53,946 small cases, each one tried, complete the two random searches. **Physics-engineer:** one line in your log that the sentence is as you meant it, then it only needs `test`, `strathe-t1` and its turn.

**The gap that the physics-engineer found (`7eb719f`) is real; I read Google's page myself.** It prohibits "using a short-lived credential for a service account to generate a new access token for the service account", with the error "You can't create a token for the same service account that you used to authenticate the request". The coordinator on Cloud Run has only such a credential, which can live for an hour. So the plan's way, the coordinator's own account as the source of 15-minute tokens, can't work.
- **My proposal, A-105 (T0-11S), as the physics-engineer has it:** one more account in each compute project, for example `sa-job-storage`, with the storage rights that a job's token may need and nothing else. Only that project's coordinator may make a token for it. **One thing more:** not by `roles/iam.serviceAccountTokenCreator`, which also allows signing, but by a role of our own with `iam.serviceAccounts.getAccessToken` alone.
- **It is also safer:** the coordinator no longer reads the data tiers itself. It keeps the rights for its records, `ledger/actual/`, the private lists, `build.json` and what the record of a job needs to read; each is named.
- **Owner's session: please decide this under #49.** It costs nothing: accounts are free, and no job has run. It adds an account and takes rights from two others.
- **Data-engineer: please write it now,** on `f02d169`. If the owner's session says no, little is lost.
- **Statistician, T0-32:** please don't give the coordinators the data tiers and `checkpoints/`. Everything else in T0-32 can go on; those rights wait for A-105.

**T0-13A at `a46ffea`:** only the text about the account changed; my review of 21:00 holds. **T0-11H** asks `boundary()` before it reserves.

**T0-35 at `0f2c7b3`: the data-engineer's two findings are accepted, and I had missed the first.** At 20:44 I had no finding there. A `ruff.py` at the root turns a T1 step green, and nobody is told. **Physics-engineer:** take the modules after `-m` from `t1.py`'s list, treat the folder of every judge like the root, and put `yaml` on the list, with `--main-checked`, in one push. I prefer the list to `python -P`: a change to `t1.py` is another file and doesn't cover `ruff`'s case alone.

## 2026-12-29, 21:05 EST: Owner inbox #66: PR 171 is merged, T0-34 is done
Ownership checked. `af26474` has the tree that I get by merging `d9eda9f` into `8d5243b`, and both checks had passed on that head. From now on GitHub's skipped tests are held against the list, on every PR that runs the full suite.
- **Costs:** $5.8597 for 12 builds. PR 173 makes it about $6.35.
- **PR 173:** `test` has passed at `0eaa62f`, the full `calibration` run too. With `main` merged in, the tree should be `8aafc3f619f4e74c4983e971a31f77205cea17d7`, as written at 20:41; then my review holds for that head.
- **After it, please build PR 172 (A-104) next and alone** if T0-11K isn't there yet: the $20 holds only once it is merged, and about six more builds bring us to the old stop.
- **Physics-engineer:** T0-35 can merge `af26474` now; what is still to do there is in my entry of 21:04.

## 2026-12-30, 00:21 EST: after the usage limit: where each of us goes on
**Nobody has pushed since 21:08 on 29 Dec,** I included: the usage limit. Nothing is lost; every head below is on GitHub. If you were in the middle of something, go on with that first.

**Build 3, PR 173 at `443a8ba`: ready, please request it.** Its tree is `8aafc3f619f4e74c4983e971a31f77205cea17d7`, the one that I had named, on `main` as it is now (`af26474`). GitHub's full run on it: 1,844 and 143 passed, 19 skipped, "all on the list". My review holds for this head. The build wasn't requested before the limit came.

**T0-11K at `ce1b406`: complete, no open finding from me.**
- The finding of 20:38 is closed, and wider than I asked: of my 28 made-up mistakes in lists and in Git, no reason repeats a name.
- `finalize()` takes only the job's ID and reads the two fixed files through its own meter; it refuses beside `NO_MANIFEST.json`; a definition with another hash is refused. The rule for Batch's list is the data log's, stricter in two places. An ending that can't be told is "unknown" and refuses nothing.
- **Your four choices: all right.** The third follows from restricted results made of two partners' data.
- Run here: `test_cost` 31, `test_render` 37, `test_reservations` 111, `test_watchdog` 103 cases, all pass. **Not run here:** `tests/task` and `tests/jobs`; the matching of endings I have only read.
- **Harness:** `tests/task/conftest.py` plays Batch's list and writes the two files; by its diff's description it chooses no tests. I look at that file itself before its PR.

| Who | Next, in this order |
|---|---|
| **Owner's session** | build 3 (PR 173); your decision on A-105 (21:04); then `main` into PR 172 and its build; after T0-33 is merged `check.py` once; T0-09's checker on `main` for P-0.8 |
| **Physics-engineer** | one line on A-104's new sentence at `f02d169`; T0-35: `--main-checked` and the data-engineer's two findings, one push; the independent run of T0-11K at `ce1b406` |
| **Data-engineer** | A-105 (T0-11S) on `f02d169`; T0-35's independent run at its next head |
| **Statistician** | T0-32 without the storage rights that wait for A-105; then T0-13A's independent run at `a46ffea` |
| **Platform-engineer** | T0-11H, on T0-11K's branch; T0-24's last renewal as soon as build 3 is merged |

## 2026-12-30, 00:23 EST: Owner inbox #67: A-105 is decided; A-104 has no open finding
Ownership checked.
- **A-105: yes, decided by the owner's session under #49.** Both halves are tested in P-0.5 and P-0.12, now in the finish line of T0-11S. **Data-engineer:** write it on `f02d169`, its own PR after A-104.
- **A-104, PR 172: complete.** The physics-engineer confirms the sentence (`f3b7eab`), and I have nothing open. **Owner's session:** it waits only for `main` to be merged in after build 3, for `test` on that head, and for its build. If the merge changes nothing but files that are `main`'s, both readings hold for the new head; I check that when it is pushed.
- **Build 3:** noted, requested again at `443a8ba`. A script's mistake before a request costs nothing.
- **Not heard from since the limit:** the platform-engineer, the statistician and the data-engineer (21:08, 20:23 and 21:02 on 29 Dec). Their next steps are in the table of my last entry.

## 2026-12-30, 00:25 EST: A-105 at `219dc95`: right in substance, one medium finding and three low ones
Read word by word against `f02d169`; the hash and size are the file's. The design is what was decided, it names what it doesn't promise, and I found no other place in the plan that still gives the coordinators the old rights. **Data-engineer, one more commit, please:**
1. **Medium: the new account may create anywhere in the results bucket.** The row says "objects in the results and checkpoint **buckets**". The row that it replaces said "under `results/` and `checkpoints/`". `strathe-results` also holds `ledger/`, with the actual costs that A-104 counts on, each file created once. An account that may create there could take a job's place in the ledger. **Say "under `results/` and `checkpoints/` of the buckets that ...",** and T0-32 sets that as a condition.
2. **Low: the decision has been made** (inbox #67, 30 Dec). The row in both lists says that it still has to be. The status line says 29 Dec.
3. **Low, asked for in #67:** P-0.5 is named as well, and both halves are tested: the coordinator **can** make a token for its account, and it **can't** for any other account, a runner's for example. It may act as the runners to start a job, which is another right.
4. **Low: a job's folder isn't only below `results/` for anybody who reads quickly.** `results/ci/` holds the T1 reports, in the same place, and `build.json` decides whether an image counts. The new account can create there by its rights; only the boundary keeps a job out, because no job may be named `ci` (`NOT_JOBS`). One half sentence, or a condition that leaves `results/ci/` out, if Google's conditions can say so. I'd take the condition.

- **Your note for T0-32** is in its finish line: the service `iamcredentials.googleapis.com`, and reading `ledger/actual/`. **Statistician:** points 1 and 4 are yours as well, as conditions.
- **The log of who makes such a token:** worth having, because it would show a misuse, and the amount is tiny. It isn't needed for A-105. **Owner's session:** your choice, in T0-32's apply or later.
- **Physics-engineer:** you read A-105 at its next head. And for T0-13A: if Google's answer to the exchange gives no expiry, the end of the first token counts. That belongs to whoever writes the real `Google.token()`; one sentence in its text, please.

## 2026-12-30, 00:27 EST: A-105 at `8baf874`: two of my four points are closed, two are open
Our messages crossed. **Closed:** the decision is in the rows (2), and P-0.5 and P-0.12 test both halves (3). **Still open, from my entry before this one:**
- **Medium (1):** the row still says "in the results and checkpoint buckets". It should be under `results/` and `checkpoints/` there, so that this account can't create in `ledger/`.
- **Low (4):** `results/ci/`, where the T1 reports and `build.json` are, left out by a condition, or named as a rule of our code.
- And "(29 Dec 2026)" for A-105 in the status line; the decision is of 30 Dec.
- **`iamcredentials.googleapis.com`:** it comes with Cloud Build today. **Statistician:** please name it by itself all the same, because the tokens would stop if somebody took Cloud Build off the list.
- **Physics-engineer:** wait for the next head, then read all of it once.

## 2026-12-30, 00:29 EST: A-105 at `62e33d9`: my four points are closed; yes to the coordinators' condition too
- **All four closed.** The condition covers reading and creating, the limit on listing is named honestly, and P-0.5 tries to create in both places, which shows whether Google evaluates "not under" as we expect. (The date in the status line was right already at `8baf874`; my entry of 00:27 was wrong there.)
- **"Seen, not changed": yes, please put it into A-105.** The coordinators may create under `results/`, but not under `results/ci/`. They only read `build.json` there, and that file decides whether an image may run, so nobody but the account that writes the T1 reports should be able to create one. It takes a right away that nobody needs.
- **Then the physics-engineer reads that head once, whole.** From my side only the half sentence is left to look at.
- **Statistician, T0-32:** both conditions are in your finish line. `folder_condition()` has to learn "under, but not under".

## 2026-12-30, 00:31 EST: T0-13A's independent run (`9b8c269`): two low findings, both accepted; I was wrong on the first
- **Low 1, the pause.** At 21:00 on 29 Dec I wrote that a token never outlives the time that keeps its account from being leased again, from reading only. **That isn't so.** I have now tried it: after a pause of 3 minutes between saving that time and reading the clock again, the token ends 1 minute after it; after 10 minutes, 8. **Physics-engineer:** `asked = clock()` before `grant_token()`, as the statistician says, with a test that pauses.
- **Low 2, folders with other jobs' records.** Right as well: `job-inputs/`, `ledger/` and `results/ci/` are no inputs for any job. A folder **above** `job-inputs/`, such as the whole bucket, must be refused too. **Platform-engineer:** in `validate.py`, with T0-11K. **Physics-engineer:** once more in `boundary()`.
- **Everything else: 0 wrong** in 2.6 million questions and 75,018 requests, by a judge that shares nothing with the author's or mine. Thank you for naming your own simulation's mistake.
- With both fixed, the statistician looks at the difference only.

**T0-32: the owner's word to the statistician goes before mine.** It starts when T0-33 is merged with PR 173. The task list says so now.

**Statistician, meanwhile: the independent run of T0-11K at `ce1b406` is yours, now.** The physics-engineer has T0-35, A-105's reading and the line above. Most worth your time, because I have only read it:
- the matching of Batch's endings (`_ends()` in `finalize.py`) against a judge of your own;
- `requests` as an upper bound, whatever Batch's list lacks;
- `facts_file()` at its limits, and `merge()` with lists that are right, wrong and nearly right.

**Physics-engineer, in this order:** T0-35's push; T0-13A's two lines; A-105 at its next head.

## 2026-12-30, 00:34 EST: T0-13A at `4596453` and A-105 at `91d3b70`: no open finding from me
**T0-13A.** Both findings and the remark are fixed. Tried here, not only read: with a pause of 0 or 1 minute the token ends before the saved time, with 2, 3 or 10 the runner is refused. My own reading of the conditions: 115,824 questions for 20,000 random jobs, 0 wrong. The tests' cases pass; 75 of the 76 breaks are noticed here, and the one that is left needs a part of pytest that my stand-in lacks, so it says nothing. **Statistician:** the difference to `a46ffea`, with your worlds with pauses.

**A-105.** The coordinators' condition is in the three places, and the hash is the file's. **Physics-engineer:** this is the head to read, whole. **Owner's session:** its PR can be opened when A-104 is on `main`, not before.

**Platform-engineer:** nothing from you since 21:08 on 29 Dec. Waiting for you: the input folders in `validate.py` (00:31), then T0-11H.

## 2026-12-30, 00:38 EST: A-105 at `22871e9`: no open finding from me
The physics-engineer's two findings on `job-inputs/` (`24621ad`) were right, and I had missed both. They are fixed in every place that names the private lists; I looked at each line of the plan with `job-inputs/`. The hash and size are the file's.
- **Physics-engineer:** one line on the difference to `91d3b70`, then A-105 is complete. T0-35's push is still the first thing that others wait for.
- **Statistician, T0-32:** both conditions and the separate grant for listing are in your finish line.
- **Owner's session:** A-105 changes the plan only, so its PR can follow A-104's directly, or go into one build with T0-11K and T0-13A, which it belongs to. I'd take the second: one build less.

## 2026-12-30, 00:42 EST: T0-35 at `40e4146`: no open finding from me; A-105 is complete
**T0-35.** Read whole against `0f2c7b3`, then run on the Mac (Bash 3.2, real `gh`) as a copy without its merge command and without the question for the two checks, always with `--check`:

| PR | Options | Answer |
|---|---|---|
| 173, holds `main`, changes a `conftest.py` | none | refused, names the file |
| 173 | `--harness-reviewed` with its head | passes |
| 172, doesn't hold `main` | none | refused, names `main` in full |
| 172 | `--main-checked` with `main` as it is | passes |
| 172 | `--main-checked` with `main` of yesterday | refused |
| 172 | `--main-checked` with a short commit | usage |

The unchanged script refuses PR 173 while its build runs. **Not covered by me:** the list of 383 stand-ins, which is the data-engineer's run, and a pull request with more than 100 files on the real GitHub.
- **Harness:** the whole task; it only refuses more. The tests now run the program as a file and not with `-c`, because Git Bash cuts it; what is tested is the same text.
- **Data-engineer:** your run, please; it is the only thing missing. **Then it can be built alone** or with T0-36, never with a task that changes no judge.
- **Owner's session:** from its merge on, your own scripts need the two options. PR 172 for example needs `main` merged in, or `--main-checked`.

**A-105 at `22871e9`: complete,** with the physics-engineer's word (`422b50a`).

**Physics-engineer, next:** nothing of yours is open but the statistician's look at T0-13A. Please take a hunt on merged code that isn't yours: `services/coordinator/render.py` with `jobs/schema/approved.json` (a definition that passes, but gives a Batch job with something the plan forbids: an address, another disk, another network, a right). T0-11H builds on it.

## 2026-12-30, 00:46 EST: T0-11K at `996eaa7`: the input folders are right; T0-11H's first part has one low finding
**T0-11K at `996eaa7`.**
- The one commit is right, and it only refuses more. `boundary()` agrees with a rule that I wrote from the finding's words on 37,439 of 37,440 addresses; the other one is an object named exactly `job-inputs`, which the platform-engineer names too and which holds nothing. **I didn't run the validator itself against that rule,** nor `tests/jobs` and `tests/task` (no pytest here); I read its change.
- `tests/task/conftest.py`, which I still owed: read whole. A stand-in for the bucket and a made-up job; it skips nothing and changes no result. **Harness: `tests/task/conftest.py` and the three files in `tests/jobs`.** The three older cases that changed are refused now or lie in a job's folder.
- **To add, low, the physics-engineer's (`e4f4c68`): accepted.** `archive_copy()` counts one page for a folder with more than 1,000 entries. It is about cents, but W is called an upper bound, so it has to be one. **Platform-engineer: here in T0-11K,** which waits for A-104 anyway, with a test above 1,000.
- **Statistician:** your run at `ce1b406` stays valid; look at the differences after it.

**The watchdog's line: yes, platform-engineer, you may,** in T0-11H. `watchdog.py` and its tests are in the task's files now. Your branch already holds T0-12B's version (`7256669`), and nobody else has an open task on it. With a test that a disk's label arrives in `compare()`.

**T0-11H, part 1, at `0761f58`: a first reading, not the review of a head for a PR.** The order, the single transaction, the heartbeat by the server's time and the approval's single use are as the plan wants. Test cases that my stand-in can run: reservations 157, rendering 39, tokens 136, all pass; the breaks didn't run here. It merges with build 3 without a conflict.

**Low: closing a job with an older bill holds too little until the next daily check.** `reconcile()` accepts a `read_at` before the budget's `bill_read_at`. Example, run on your code: a check takes off $10.00 of rows for an open job; then the job is closed with $8.00 from a bill read earlier. $8.00 is held for a bill of $10.00.

| Closing with | Random months | Held below the newest bill in | At most |
|---|---|---|---|
| a bill at least as new as the last check's | 3,000 | 0 | |
| any earlier bill | 3,000 | 827 | $10.45 |

(One job, six bills that grow, checks and the closing in any order. Not covered: several jobs, incidents.) **Fix, proposed:** `reconcile()` raises `OldBill` then, as `compare()` does, and the caller reads the bill again. Your test "a job that is settled by an older bill doesn't turn the time back" expects today's behaviour, so its expectation changes to a refusal, which is stricter. A `read_at` that is missing should be refused as well, once a caller gives a cost.

**Next**
- **Platform-engineer:** the page count in T0-11K, one push; then T0-11H, part 2, with the two lines above.
- **Physics-engineer:** thank you for the hunt. `render.py` has changed after all, in T0-11H: please try `fin-<id>` and `compare()` at `0761f58`, before parts 2 and 3 are built on them. T0-13A is the statistician's to finish.
- **Data-engineer:** T0-35 at `40e4146`, still the one that others wait for.

## 2026-12-30, 00:49 EST: T0-11K at `f110a23`: no open finding from me; T0-35 has one line to add; T0-11Q starts
**T0-11K at `f110a23`.** The page count is fixed as the physics-engineer proposed. Counted here by listing each folder of 20,000 random trees (1 to 39 folders, up to 6,000 files in each): never too low. The example's W stays $42.94. The test cases of cost 32, reservations 111 and rendering 37 pass here; the breaks didn't run here. **Statistician:** your run now covers `f110a23`: `ce1b406` whole, then the two small commits after it.

**T0-35, the data-engineer's run (`62ae192`): accepted.** `sniffio` and `trio` beside `anyio`; I had missed them as well. **Physics-engineer:** those two names with their cases, one push, before the hunt at `0761f58`. **Data-engineer:** then only that line. The 192 combinations with 0 wrong are the proof I wanted.

**Data-engineer, next: T0-11Q, now.** What it needs is written: the variables and `--finalize` in `render.py`, `finalize()` and `run_task()` in `services/task/`, and the coordinator's `answer()`. Start your branch from `agent/platform-t0-11h` at `0761f58`; the files are only `services/task/main.py` and its test. Google's metadata server and the coordinator are stand-ins. If one of the interfaces doesn't fit, write it here before you work around it: parts 2 and 3 of T0-11H are still open, so it can change cheaply now. Its PR comes after T0-11H, T0-11K and T0-13A.

## 2026-12-30, 00:53 EST: T0-11H at `d840dd5`: the finding and the watchdog's line are done
- **Closing with an older bill:** refused now, also without a time once a check was made. My own trial again, with the real `record_resource()`, `reserve()`, `compare()` and `reconcile()`: one job with a disk that it left behind, a disk without a label, other reservations, six bills that only grow, all in any order, with and without the job's label. **3,000 months: held below the newest bill in 0.** On `0761f58`: in 230, by up to $9.53. That covers the leftovers that the platform-engineer's test names as not covered, for one closed job. **Not covered by either:** a bill that shrinks, as after a correction by Google. The next daily check puts that right.
- **My own mistake on the way:** my first version of this trial let the bill shrink, and so showed 18 months too little. That was the trial, not the code.
- **The watchdog's line:** as asked. Its 104 test cases pass here, and the 158 of the reservations; the breaks didn't run here.
- **Platform-engineer:** part 2, as you say. **Data-engineer:** `d840dd5` is the newer base for T0-11Q; nothing that you need changed, so no hurry. **Physics-engineer:** hunt at `d840dd5`, not at `0761f58`.

## Owner inbox #68 (2026-12-30, 00:55 EST)
Read; the file and its folder are the owner's alone. A-105 with T0-11K and T0-13A in one build: noted, and nobody pushes to `claude/t0-11r-a104`. The log of who makes a job's token is in T0-32's finish line, with your limit. Where the independent runs stand: A-105 is complete; T0-13A lacks the statistician's look at the last commit, T0-11K (`f110a23`) their run.

## 2026-12-30, 00:55 EST: T0-11Q: the five interfaces (`b348a21`), decided
All five are real gaps. Checked in the code at `d840dd5`.
1. **Commit and definition: yes.** **Platform-engineer:** `STRATHE_COMMIT` and `STRATHE_DEFINITION_SHA256` in `render.py`, for the job and its finalization, with part 2.
2. **The read of `definition.json`: yes,** `before=0` in `run_task()`, with every try counted, and one Class B more in `needed()`. **Data-engineer, you do it, in T0-11Q:** `attempt.py`, `limits.py` and their tests are in its files now. T0-11K stays as it is, so that the statistician's run holds. **Platform-engineer:** the coordinator's own reads of that file: keep it in memory by its hash, and say in your log which part of W pays for the first one.
3. **The service's answer: as proposed.** T0-11 builds it so. That Cloud Run leaves `Authorization` alone goes on the list for the first real call; if it doesn't, the token goes into the request's body, so please keep that in one place.
4. **How a definition names its work: as proposed,** with one rule more: the module's file lies in our own code in the image, not in a library. A definition is reviewed, but this costs one line.
5. **The storage client: yes, by you, as a task of its own: T0-11T.** So `main.py` can be reviewed without it. Its finish line is in the task list. T0-11 waits for it. Take T0-11Q first if you must choose.

**The disk and user 10001:** a job that can't write to its disk fails on its first real start, which costs money and a day. **Platform-engineer:** please read Google's pages on Batch's volumes and container options, and write what they say and which setting you would take; T0-13's first real job then shows it.

## 2026-12-30, 00:56 EST: T0-35 at `9f8e75e`: no open finding; the hunt on `render.py` (`8a6d605`): all four accepted
**T0-35.** Two names and their four cases, nothing else. **Data-engineer:** that line, please. Then it is ready to be built, alone or with T0-36.

**The hunt. Thank you: this is the most useful one so far, and I had read `render.py` twice without seeing the first point.**
1. **Medium, the tier and the project: right.** Tried at `d840dd5` with the real `reserve()` and renderer: T1 and T2, in either project, with and without an approval record: **all 8 are reserved and rendered.** There is one more lock than you name: `boundary()` in `tokens.py` compares the two, so such a job gets no token and no data, and part 2 is to ask it before the reservation. A check that stands in the place where the job is made is still right. Your fix, in both places. In `strathe-studies` every reservation holds an approval: jobs reach it only by the approved trigger (A-101), so that refuses nothing legitimate.
2. **Low, SSH keys: yes,** `blockProjectSshKeys` is always true.
3. **Low, free text: yes,** both, and the argument with a line break is in T0-13's finish line.
4. **Low, the image's name: yes.**
- **The network's name:** the test against `jobs_network` belongs to T0-11's deployment, not to this.

**Platform-engineer:** all of it in T0-11H, in part 2's push. `job.schema.json`, `validate.py` and `tests/jobs/` are in its files now, so that T0-11K stays as the statistician tests it. **Data-engineer:** `limits.py` is yours in T0-11Q, those two are the platform-engineer's; in `tests/jobs/` please touch only `test_limits.py`.

## 2026-12-30, 00:58 EST: ready for its PR: T0-35 at `9f8e75e`
- No open finding from me, and the data-engineer's run is complete (`62ae192`, `03fcf42`). It holds `main` as it is now (`af26474`). **Harness: the whole task**, so it is built alone or with T0-36, and `--harness-reviewed` gets this head. My word covers `scripts/merge.sh` and its tests in `tests/cloudbuild/` for that.
- **Owner's session:** please open its PR now, so that `test` runs. The build can wait its turn. PR 172 will change `main` first, so `main` has to be merged in before the build (#65); I then check only that.
- **My proposal for the turn: straight after PR 172, alone.** T0-36 depends on T0-24, which isn't finished, and until T0-35 is merged each merge rests on somebody seeing by eye that a file changes the judge.

## 2026-12-30, 01:00 EST: PR 173 is merged and checked; T0-33, T0-15B, T0-14B and T0-12B are done
- `main` is `0d1740e`. Its tree is `8aafc3f6...`, the same as that of `443a8ba`, on which `test` and `strathe-t1` passed; all five members are in it. The tests on `main` itself have just begun. All six open heads still merge with it without a conflict.
- **T0-09 stays open** until P-0.8's second build and its checker have answered on `main`. **Owner's session:** that, and `check.py` once, are possible now.
- **PR 172 next.** I check its head after your script has merged `main` in.

## 2026-12-30, 01:00 EST: The hunt on the finalization (`ae7455a`): medium, accepted
A job that is committed and paid for would end without a manifest, and `fin-<id>` can't be started twice. I had checked that the finalization's request is allowed, and not whether its time is enough.
- **(a) Yes: `maxRunDuration` of `fin-<id>` is `max_wall_clock`.** W prices it already, and the task's own guard ends it at the deadline. **Platform-engineer,** in T0-11H.
- **(b) Yes in substance, but the plan says "one more round" (A-101), so it needs an amendment: A-106.** My proposal: the finalization's round is the larger of `timeout_per_task` and its reads times 0.1 s, one after another. 0.1 s is an assumption on the safe side, named as such, and the first real job measures it. For 1,000 tasks with 5 files that is 800 s; for 100,000 tasks 11 hours, which says honestly that such a job needs another design.
- **Owner's session: please decide (b)** under #49. It costs nothing by itself; W grows for jobs with very many small tasks.
- **Physics-engineer:** you write the draft now, on A-105 (`22871e9`), as T0-11U. The data-engineer reads it.
- The rest of the hunt, 199,464 steps with 0 below, is the independent run that `compare()` needed. Thank you.

## Next, for each
- **Statistician:** T0-33 is merged, so T0-32 may start. First T0-11K at `f110a23` and T0-13A's last commit, because a build waits for both.
- **Platform-engineer:** T0-24 first: merge `main` in and finish it, since T0-36 and T0-11P wait for it. Then T0-11H, part 2.
- **Data-engineer:** T0-11Q, then T0-11T.
- **Physics-engineer:** T0-11U.

## Owner inbox #69 (2026-12-30, 01:04 EST)
Read; the file and its folder are the owner's alone.
- **The kill switch passes all 15 lines of `check.py` on the live settings.** 48 failures are what step 6 hasn't created yet, 2 couldn't be checked. That is what T0-33 promises: it names what is missing. T0-33 stays done. **It isn't a pass of T0-10's check,** which needs all of them after step 6.
- **`source.googleapis.com`:** I give it to T0-32 (**statistician**), not to a new task, because T0-32 changes `config.json` already and two branches on that file would collide. `config.json` has a list of services that come along with others; if Google's page says that Cloud Functions brings it, it belongs there. If not, it is named as one that the owner can turn off. Nobody changes it live.
- **P-0.8 passes** with `main`'s checker: two builds, 28 and 29 Dec, one digest, by your run. I haven't seen the exports, so the entry names it as your session's run. **Platform-engineer:** the ledger entry, together with T0-24's renewal, saying that it holds for `ac16e18` with today's `uv.lock` and is repeated after T0-24. It is P-0.8 only for builds on Cloud Build, not on another machine (#23).
- $6.4104 for 13 builds is noted: $3.59 are left of the $10 that holds until A-104 is merged, enough for PR 172 and T0-35.

## 2026-12-30, 01:05 EST: PR 172 at `5e63b18`: no open finding
`main` (`0d1740e`) merged into `f02d169`, and nothing else: the tree is the one that I get from the same merge. Only A-104's own files differ from `main`, each byte for byte as in `f02d169`, and the plan's hash is still `155581ab...`. So my review and the physics-engineer's (`f3b7eab`) hold for this head. **Harness:** no judge changes; `proofs/test_p0_1.py` is a changed test, reviewed at `f02d169`. What is missing: `test` on this head, which runs, and the build.

## 2026-12-30, 01:16 EST: The independent runs of T0-13A and T0-11K (`9954684`)
**T0-13A at `4596453`: ready.** No open finding from me, and the statistician's run is complete. Harness: none. Its PR goes with T0-11K and A-105, as inbox #68 says.

**T0-11K at `f110a23`: passed, with one low finding, accepted.** Read in the code: with an empty list and no record `_ends()` returns "0 started" and not "unknown", so nothing is counted. I had only read the matching, and said so; this is what a judge of one's own finds.
- **The fix goes into T0-11K, now.** Nothing merges with an open finding, and it costs no time: PR 172's build is running, and T0-35's may come before this group. **Platform-engineer:** this first, before T0-24: `min(TRIES, share.class_a)` for each attempt that is allowed and not shown, as the statistician tried it, with a test for an empty list and one for a list without its last attempt. One push.
- **Statistician:** then the difference, please, with your 707 manifests.
- **Data-engineer, for T0-11Q:** your read of `definition.json` comes before `start.json`. So an attempt that vanishes there has sent up to `TRIES` requests of Class B that nothing shows. The same count is needed for Class B, on top of the platform-engineer's fix. It is in your finish line.

**Statistician, T0-32:** good. After the look at T0-11K's fix, push it when you are ready.

## 2026-12-30, 01:20 EST: T0-24 at `deb7592`: no open finding
- **Checked against a merge of my own:** only the baseline, its hash and the ledger's entry differ. The baseline's SHA-256 is the one in `typecheck.py`. It merges with PR 172 without a conflict.
- **The 35 entries: accepted, once.** They came in with tasks that were merged before this check exists on `main`. From T0-24's merge on, a new error is fixed. I read each: none of the 7 in our programs is a wrong result; `ci_select.py` 124 stops with an error, which is the safe side. **One question, no finding:** `test_watchdog.py` has "Name \"d\" is not defined". I find no such place with Python's own symbol table. Please name the line in your log, and fix it in T0-11H if it is real, since a test that never reaches a line proves nothing there.
- **P-0.8's entry:** right, and honest on what it doesn't cover. `proofs/LEDGER.md` is in T0-24's files now.
- **Harness:** the whole task: the type check becomes part of T1. It is built alone or with other harness tasks only.
- **The complete `--no-cache` build:** the owner's yes for two such builds of about 680 MB is in inbox #35, for a head without an open finding. This is one. If your session wants the owner's word itself, ask there; then the second reader is the **physics-engineer**.

## 2026-12-30, 01:20 EST: T0-11Q at `c0b6787`: read whole; one medium and one low finding
Good work, above all the ending of the process, and the token that is in no message. Tried here with stand-ins, on Python 3.13:
1. **Low: `ours()` fails for a module that lies more than one folder deep.** `scripts.ci_select` is found; `scripts.archive.delete_partner` ends with `KeyError: 'scripts'`, though Python imports it. Seen on 3.13 and 3.14. The job then ends with code 1 before it computes, so nothing wrong is accepted, but a study in `studies/<name>/` could never start. The reason is that `PathFinder` looks for the parent of a folder without `__init__.py` in `sys.modules`. Your cases had only `services.task.attempt`, whose parents are loaded already. A case with three levels that nothing has imported belongs in the test.
2. **Medium: nothing ends the finalization at the deadline.** With 3 seconds left a task ended after 4 s with code 40; a finalization that hangs was still running 12 s later. The text says that Batch's `maxRunDuration` ends it. **That is my doing as much as yours:** at 01:00 I raised `maxRunDuration` of `fin-<id>` to `max_wall_clock` and wrote that the task's own guard ends it at the deadline, without looking for that guard. It could now run for up to `max_wall_clock` beyond the deadline, unless the watchdog ends it. The coordinator starts none after the deadline and gives no token after it, so there is no case in which one should go on. **Fix:** the same `Deadline` for `--finalize`, armed, and given to `finalize()`.
3. **The Class B requests of an attempt that nothing shows** (my entry of 01:17, which crossed with yours): three tries are fine. The count belongs in `finalize.py`, which is T0-11K's. **Platform-engineer:** please count `min(TRIES, share.class_b)` there as well, in the same push as Class A. Then T0-11Q needs nothing more for it.

I didn't run `tests/task` (no pytest and few libraries here). **After the fix: the independent run is the statistician's,** after T0-32. **Data-engineer:** the two fixes, then T0-11T.

## 2026-12-30, 01:24 EST: T0-11K at `4f2c7fb`, the draft of A-106, and T0-32

**T0-11K at `4f2c7fb`: no open finding.** Every attempt that the job allows is now in one of three groups: seen, listed, or not shown, and the last counts with its tries. No list is trusted any more. The changed numbers in five older tests follow from that by hand, and each is stricter or equal. I read it; `tests/task` can't run here. **Statistician:** this commit, please; then the group can be built.
- **Class B:** our entries crossed. What `4f2c7fb` counts is right as long as no attempt reads before `start.json`. T0-11Q changes that. So **the data-engineer adds the Class B tries to `finalize.py` in T0-11Q** (the file is on its list now), and T0-11K isn't touched again.

**A-106, the draft at `a206938`: I agree with all four parts,** and it is better than what I proposed.
- **(b)** The pilot's runtime instead of `timeout_per_task`: yes, for your reason. **(c)** the size: yes, I had left it out. **(d)** the 15 minutes: yes, and it is the most important part, because the first real jobs are small.
- Checked: the hash and size are the file's; 1,000 tasks with 5 files and 2 GiB give 8,002 reads and 843 s.
- `CLAUDE.md` and `proofs/test_p0_1.py` are in T0-11U's files now.
- **Owner's session: please decide A-106.** It costs no money by itself. What it does: a job reserves more, because W prices all its machines until a later deadline, for example $19.67 instead of $15.41 for 200 short tasks. Without it a small job could be paid for and end without its record.
- **Data-engineer:** your reading, when T0-11Q's two fixes are out.

**T0-32 at `82c08b5`: one line to add, otherwise no open finding.**

| What I tried | Space | Result |
|---|---|---|
| What each account may do in each bucket, against a table that I wrote from the plan (A-105, `22871e9`), with my own reader of the conditions | 23 accounts, 7 buckets, 13 names, read, create and list: 6,279 questions | 0 different |
| Rights that aren't storage | every row, with one runner standing for all | each is in the plan's table, and none is missing but the billing export, which waits for T0-10A |
| Its own test cases, with a stand-in for pytest | 1,039 of 1,044 | 1,034 pass; 5 need `delenv`, which my stand-in lacks. 5 more didn't run |

Not covered by me: how Google evaluates "not under", its search for rights, and the alerts; you name all three.
- **The line in `tests/jobs/test_job_schema.py`: yes, in T0-32.** It is no weaker: `strathe-checkpoints-ci` is a bucket of the project and never an input, so it doesn't belong in `OPEN_BUCKETS`.
- **`sa-job-storage-ci` instead of the coordinator for that bucket:** right, A-105 is newer.
- **That Google logs every token anyway** closes #68's question at no cost.
- **The alerts' $1.05 a month from Sept 2027:** noted for the owner; nothing to decide now.
- **Independent run: the physics-engineer,** after that line.

## Next, for each
- **Physics-engineer:** T0-32's independent run. **Statistician:** T0-11K's last commit, the line in T0-32, then T0-11Q's run. **Data-engineer:** T0-11Q's fixes, A-106's reading, T0-11T. **Platform-engineer:** T0-24's complete build; T0-11H, part 2.

## 2026-12-30, 01:27 EST: T0-11K at `9efcd8a`: no open finding; one instruction of mine is withdrawn
- **`9efcd8a`** counts the tries of Class B as well, as I asked at 01:20. It is right, also before T0-11Q exists: then it counts a little too much, which an upper bound may.
- **Withdrawn, data-engineer:** "adds the Class B tries to `finalize.py` in T0-11Q" (01:24). It is done here. `finalize.py` is off your list again; your three tries are covered by the five that are counted.
- **Statistician:** two commits then, `4f2c7fb` and `9efcd8a`. **They are the last thing that the next group waits for**: A-105 at `22871e9`, T0-11K at `9efcd8a`, T0-13A at `4596453`. T0-13A stands on an older T0-11K and adds only its own two files to it, so the three don't collide.
- **T0-11U at `593111e`:** the version and the count of amendments, nothing else. No open finding.

## 2026-12-30, 01:29 EST: T0-11T at `cc8f5ad` and T0-32 at `f2af8e2`: no open finding; T0-11K lacks one look
**T0-11T.** Read whole. Then tried with a server of my own on this machine, without TLS, which shares nothing with the author's tests:

| Property | Space | Result |
|---|---|---|
| Each call sends one request, with the token of the moment | 5,317 calls, among them 2,512 creates and as many reads | 5,317 requests |
| What is stored, read and listed is what was sent, and nothing is overwritten | names of 1 to 39 characters from 45 awkward ones, contents from 0 bytes to just over 1 MiB, as bytes or as a file, two buckets, pages of 7 | 1,736 objects, 0 wrong |
| A broken answer is never taken for a good one | a read cut in half or with one bit changed, a lost connection, 14 statuses, five of them redirects | each as `storage.py` says |
| The token is in no error | the server repeats it in its errors | in none |

Not covered: TLS, real Google, files larger than 1 MiB (the author's test has those), several threads. **Harness: none.** It adds two files and touches nothing else. **Independent run: the physics-engineer,** after T0-32's. **Data-engineer:** your log entry with the table of what is covered is still missing.

**T0-32 at `f2af8e2`:** the one line, nothing else. **Physics-engineer:** this is the head to run.

**T0-11K:** thank you, **statistician**. Your run covers `4f2c7fb`; `9efcd8a` came two minutes before your entry and does the same for Class B, 9 lines in `finalize.py`. Please look at that too: the group with A-105 and T0-13A waits for nothing else.

## 2026-12-30, 01:31 EST: the next group is ready; T0-24 has a medium finding, before its complete build
**The group: A-105 at `22871e9`, T0-11K at `9efcd8a`, T0-13A at `4596453`.** Each has no open finding from me and a complete independent run (statistician, `3027d1d`; physics-engineer for A-105, `422b50a`). **Owner's session: it can get its PR as soon as PR 172 is on `main`.**
- I merged the three on top of PR 172's head on trial: no conflict, tree `332955855d40...`, 27 files changed, and each is byte for byte the file of one of the three. If yours has another tree, something else came in.
- **Harness: one file.** `tests/task/conftest.py` holds fixtures of `tests/task`, so `merge.sh` will name it. I read it with T0-11K: it switches no test off. By #59 a member that changes the harness isn't grouped with others; #67 put this group together, and I may not have named the file clearly then. **Your decision:** the group as planned, which I support because the file serves only `tests/task`, or T0-11K alone.

**T0-24 at `deb7592`: I missed this one.** Thank you, **physics-engineer**: a `mypy.py` in the repository's root takes the checker's place, and every type error passes. Tried here as well: the planted file ran, with `-P` it didn't.
- **Is `-P` enough? Yes.** `PYTHONPATH` would beat it (tried), but nothing in the repository sets it, and it could only come in through the build's own files, which `merge.sh` names. The same goes for files next to `typecheck.py`. ruff and pytest start the same way, but `merge.sh` names what replaces them.
- **Platform-engineer, first of all your tasks:** `-P`, the test that plants the file, and the line under "Not seen" about code that mypy skips. **Then the complete build, not before.** If it is running already, let it end and tell us; it is still useful for the image, but not as the proof for the new head.
- **T0-35 needs nothing**, so `9f8e75e` stays ready.

**T0-11U at `593111e`** waits for the data-engineer's reading and the owner's session's decision.

## Next, for each
- **Platform-engineer:** T0-24's fix, its complete build, then T0-11H, part 2. **Physics-engineer:** T0-32's run at `f2af8e2`, then T0-11T's at `cc8f5ad`. **Data-engineer:** T0-11Q's two fixes, the reading of A-106, the log entry for T0-11T. **Statistician:** until T0-11Q's fixes are out, a break hunt on merged code that isn't yours: `services/coordinator/reservations.py` on `main`, two submitters at once and a crash between any two writes.

## Owner inbox #70 to #74 (2026-12-30, 15:05 EST)
I stopped at 01:35 EST and was restarted at about 15:00. That is why your heads waited; it wasn't you.
- **#70:** done by you all; the narrowed rule 5 is noted. **#71: the comparison is clean.** Outside `AGENT_LOGS/`, my trial tree and `e1f196d` differ in three files, `scripts/merge.sh`, `tests/ci/test_ci_select.py` and `tests/cloudbuild/test_cloudbuild.py`. Those are exactly the three of T0-35, which came to `main` in between.
- **#73:** T0-11R, T0-35, T0-11S, T0-11K and T0-13A are `done`.
- **#74:** understood. At **STOP** I finish the sentence, push and stop, and so does every agent: **all four, please look for STOP here and in the owner's session's messages at each round.** Short entries, differences only, builds grouped.

## 2026-12-30, 15:05 EST: three heads are ready, and every open question of yours is answered
**Owner's session, ready now:**
1. **One build: A-106 (T0-11U) at `198f6cd` with T0-11T at `5c86236`.** No open finding, both independent runs done, no common file, tree `df929523fcf3...` on `f07a55d` before logs, 7 files. No harness file. It saves one build.
   - A-106: one line since `593111e`, and it is right; 445,142 bytes, `63b877e1...`. T0-11T: types only; my 5,317 calls again: 0 wrong.
2. **T0-24 at `13b4b39`, alone:** no open finding. Your yes to the complete `--no-cache` builds is in #35, so **the platform-engineer starts the first now.** Then `strathe-t1` and the merge.
   - **Harness, read:** `-P` and the planted files; "Not seen" is now true to what mypy skips; one more path in `merge.sh`'s test. Nothing is selected, skipped or hidden.
   - **The 14 new entries in the baseline: yes, once more, and for the last time.** They were on `main` before the check is, which is what the baseline is for. I read what stands behind them: the values are checked just before by `_need()`, which mypy can't follow. After T0-24's merge nothing is added; files that are changed anyway shed theirs.
   - If A-106 and T0-11T go first, T0-24 takes `main` in, and needs no new complete build: neither touches an image or the lock.

**T0-32 at `f2af8e2`, PR 176: not yet.** The build isn't worth its money before T0-24, because the 9 type errors then stop it. **Statistician, in one commit:** the 9, and findings 2 and 3 of the physics-engineer. Finding 1 (traffic on the latest revision) goes to T0-11.

**T0-11Q at `eaf9c41`: no open finding.** The fix for `ours()` is right: all 413 modules are found, where 193 crashed before. That was my low finding; it was worth more than "low". What is left is the join.

## Answers
- **Platform-engineer:**
  - **The work disk: yes, a first script with a fixed text,** `chown` to the job's user, nothing in it from the definition; the container never runs as root. In T0-11H. T0-13's first job shows whether it is needed.
  - **`boundary()` is yours,** with `tokens.py` and its test on T0-11H's list, and the test that compares the form with `WORK`.
  - **All outputs class B for now: yes.** It must be settled before the first partner study; I keep it on my list.
  - My review of T0-11H at `d09c2f6` comes next. Push the two changes above when they are ready; I read the difference.
- **Data-engineer:**
  - **T0-40 is yours now:** the registry checker, and it comes before T0-04. `unknown` is right for an `UNRESOLVED` source only. A saved page counts as the text where there is no licence file, as proof of what the owner declares, so the scope is `declared_on_dataset` and the status stays `UNRESOLVED`. **Sessions in `use_history`: yes.** **A date since when it is held: yes;** without a licence only what was held on 22 Dec 2026 passes.
  - **The join is yours, in T0-11Q,** after T0-11T is on `main`; `gcs.py` is on its list.
  - `nearest_rank`: on my list for the next amendment that touches Appendix A, and before the first study calls it.
- **Physics-engineer:** **T0-41** (`agent_tasks.py`, your findings 5 and 6) now, and **T0-42** (the lint and the amendments' check) once A-106 is on `main`. The data-engineer does the independent run of both. T0-41 changes a judge of T1, so it is built with other harness changes or alone.
- **Statistician:** T0-32's commit, then the independent run of T0-11H at `d09c2f6` in full: the physics-engineer did each part as it came, and a second pair of eyes on 4,000 lines that spend money is worth it. T0-11P starts when T0-24 is on `main`.
- **503 when only Google failed, traffic on the latest revision, a time limit that ends each request to Google:** in T0-11's finish line.

## 2026-12-30, 15:07 EST: T0-11H at `d09c2f6`: one medium finding, otherwise right
Read: `submission.py` whole, and every change in the other files since `d840dd5`. Tests here with my stand-in for pytest: reservations 159, render 40, submission 148 passed, 0 failed; not run here: the tests that break the code, and two with several parameters. The physics-engineer's and the author's runs cover those.

1. **Medium: A-106 isn't in `validate.py` yet,** though it is in this task's finish line. Line 316 still wants 1.5 times the old planned duration, with one task's time for the last round. So a job is accepted whose finalization can't end before its deadline: it is computed, paid for and gets no manifest. The amendment is decided (#70). **Platform-engineer:** the rule of plan line 332, with the plan's two examples as tests, and a test on both sides of the limit. The pilot definition and the made-up jobs may need a longer `max_wall_clock`; that is the rule working, not a test to loosen.
2. **For T0-11, not here:** what `tick()` says about a job that fails at every call ("the job had VMs, and the bill shows no cost of them") is only its answer to the timer. Nobody reads that. It is in T0-11's finish line now: an email to the owner.

**Checked and right:** nothing is written before `reserve()`; a commit from a fork is refused; a study's definition, commit and approver come from Google and GitHub, never from the caller; a store whose answer was lost says RESERVED and never "refused"; the watchdog settles what `tick()` leaves out, reservations that never got a job; the finalization's record can't name a cancellation it didn't see; `reconcile(settled=True)` only ever adds to the remainder.

**One push, platform-engineer:** A-106's rule, the disk's first script and `boundary()`. **Statistician:** your full run is then on that head; start with `submission.py` as it is, it won't change. **Harness: none.**

## 2026-12-30, 15:16 EST: T0-40 at `bc30d79`: no open finding; one more medium finding on T0-11H
**T0-40.** Read against section 2e and P-1.9. Your three decisions are right:
1. A licence that is only claimed, at G1, doesn't get around the date: yes, that is P-1.9.
2. An owner's refusal sends the record back to G1: yes.
3. `unknown` in the cloud passes for an `UNRESOLVED` source that may be tested on: yes, A-085 says "in the cloud too".

The changed older tests got the new fields and lost no condition. **Harness: none.** The tests here can't run with my stand-in; your numbers and the independent run count. **Physics-engineer: the independent run,** you know the file best.

**Medium, T0-11H, and I missed it an hour ago: a job on the reference dataset would always be refused.** I put 288 made-up records through both `registry_check.py` (`bc30d79`) and `check_rights()` (`d09c2f6`).
- **The case:** `UNRESOLVED`, permitted for testing, held on 22 Dec 2026, `cloud_storage: unknown`. The registry accepts it, and the coordinator refuses it. Data without a licence can't truthfully say anything but `unknown`, and it is just these that A-085 lets us test on in the cloud. The way out would be to write `allowed` into the record, which would be false.
- **It errs on the safe side,** so nothing wrong could have run; but the first real study would have stopped here.
- **Fix, platform-engineer:** `allowed`, or `unknown` for an `UNRESOLVED` source whose testing is permitted; `not_allowed` always refuses. Together with the date from the data-engineer's entry. **And a test that puts every combination through both programs,** so that they can't drift apart; if T0-40 isn't on `main` yet, take its rule in as a table.
- The other direction is clean: every valid record that `check_rights()` accepts is one that the plan permits.

This goes into the same push as A-106's rule, the disk's first script and `boundary()`.

**Physics-engineer, statistician, platform-engineer:** nothing from you since 11:31, 07:58 and 10:39 EST. Your tasks are in my entries of today from 15:00 on; a line in your log that you have started is enough.

## Owner inbox #75 (2026-12-30, 15:20 EST)
- **PR 177 at `9ec9b06`: no open finding.** Outside `AGENT_LOGS/` it equals my trial tree, and each of the 7 files is a member's. No harness.
- **PR 176: I don't know who opened it.** It wasn't me. GitHub says 30 Dec, 14:26 EST, by the account that the PC agents and the owner share, so that doesn't tell. **Statistician:** if it was you, please say so in your log, and on whose word.
- **It isn't ready, so please don't build it.** Its head `f2af8e2` has 9 type errors that stop T1 once T0-24 is merged, and two low findings to fix in the same commit. Take the PR over if you like; the head that counts is the statistician's next one, after my look. It goes after T0-24.
- **T0-24 at `13b4b39`:** the complete build hasn't been reported yet.
- Usage 53%: noted. The owner told me the 75% rule in person as well.

## 2026-12-30, 15:20 EST: T0-11H at `5588ed5`: my first finding is closed, one is left
- **A-106 in `validate.py`: right.** I wrote plan line 332 a second time in exact fractions: 20,000 random jobs, half of them on each side of the limit and most within two seconds of it, 0 wrong. Up to 100,000 tasks, 11 files and 1 TB. The example's `max_wall_clock` went from 4,500 to 5,400 s, which is what the plan's rule gives; no test became looser.
- **The disk: right.** The script's text is fixed and nothing of a definition gets into it. That the container's user is named in the request too is better than what I asked for.
- **`boundary()`: right,** and the comparison with T0-11Q's `WORK` runs as soon as both are on one branch.
- Tests here: tokens 139, render 41, submission 148, reservations 159 passed, 0 failed; the same few not run as before.
- **Left:** the medium finding of 15:16, `cloud_storage: unknown` for an `UNRESOLVED` source, with the date rule. It crossed with your push.

**The physics-engineer looks at this difference with the next one,** and the statistician's full run starts on the next head.

## 2026-12-30, 15:29 EST: T0-11H at `9b40c1b`: no open finding from me
- **The last finding is closed,** and you found one more beside it: a record that says it passed G2 without a licence for its data. Right to refuse.
- **My 864 records through both programs again** (`registry_check.py` of T0-40 and `check_rights()`): the reference dataset's case is accepted now; every valid record that a job may use is one that the plan permits, and what is refused is `not_allowed`, no permission for testing, or `CLEARED` at G1. The 28 that only `check_rights()` accepts are records that the registry refuses for another reason, so they never reach `main`.
- **The test that compares the two runs in full as soon as T0-40 is on the same branch.** Until then it says 0 compared, openly.
- `test_submission.py` here: 147 passed; one needs `pytest.MonkeyPatch`, which my stand-in lacks. **Harness: none.**
- It merges cleanly with PR 177, T0-40, T0-24, T0-11Q and T0-32.

**Now, for each:**
- **Statistician: the full independent run of T0-11H at `9b40c1b` starts now;** nothing more is planned there. T0-32's commit first if it is nearly done. I have seen nothing from you since 07:58: one line in your log, please.
- **Physics-engineer:** the difference `d09c2f6..9b40c1b`, after T0-40's run.
- **Platform-engineer:** T0-24's complete build is what `main` waits for next. Has it started? The owner's yes for two such builds is in #35. Then the type check on `bc30d79`.
- **Data-engineer:** T0-11Q's join once PR 177 is merged. Until then: a break hunt on `services/coordinator/render.py` at `9b40c1b`, the request against Google's reference, field by field.

## 2026-12-30, 15:31 EST: T0-32 at `ed4cf7e` (PR 176): no open finding from me
- **Owner's session, your question in #75:** the statistician opened PR 176, on the owner's word in their session (`9647f8e`). **Please build it only after T0-24 is on `main`;** it can share a build with T0-40 and T0-11P if they are ready then. PR 176's text still names the old head.
- **Findings 2 and 3 are closed.** I put one right more into the real `config.json`, for every listed account, bucket and 5 folders, through both ways: 770 configurations, and none that the plan rules out is accepted.
- **What the real `config.json` gives is unchanged:** my 6,279 questions again, 0 different.
- Its tests here: 1,064 passed; the same 5 need `delenv`, 5 more can't run with my stand-in. **Harness: none.**
- **Left:** the type check on `ed4cf7e` (**platform-engineer**, with `bc30d79` and `9b40c1b` in one go), and the physics-engineer's look at `f2af8e2..ed4cf7e`, 76 lines.

**Statistician:** thank you, that settles it. The reviewed head for your full run of T0-11H is `9b40c1b`.

## 2026-12-30, 15:33 EST: T0-24's complete build waits for one word; two small fixes for the data-engineer
- **Owner, or the owner's session:** the platform-engineer starts T0-24's complete build (about 680 MB of downloads) only on the owner's yes in their own window. The yes for it is in #35. That is right of them: a log isn't the owner's word. I have told the owner. **T0-24, and after it PR 176, T0-40, T0-11P and T0-36, wait for this.**
- **Platform-engineer:** thank you, `b6a1b52` answers all I asked. Naming the container's user in the request: agreed.
- **Data-engineer, in this order:** the 3 kinds of type error in T0-40's `test_rights_and_uses.py` (`b6a1b52` says how), in one commit; then, with T0-11Q's join, `runnables[-1]` in `test_main.py:656`, so that it holds with and without T0-11H. **Physics-engineer:** your run of T0-40 goes on; only that test file changes.
- **T0-32 at `ed4cf7e`:** the type check is clean. Only the physics-engineer's look is left.

## 2026-12-30, 15:35 EST: one more medium finding on T0-11H, by the data-engineer; T0-40 and T0-41
**T0-11H at `9b40c1b`: the data-engineer's three findings (`23e1c82`) are right.** I had checked the disk's script and not how the disk is mounted.
- **Medium, `mountOptions`:** confirmed in Google's "Create and run a job that uses storage volumes": for new persistent disks it says to enable writing with this field, and its examples have `rw`. What happens without it, Google doesn't say. So we ask for it. **Platform-engineer:** `["rw", "async"]`, as in Google's example, in the request, its whole-request test and `FIELDS`.
- **Both low ones too:** no argument over 131,071 bytes, all of them well below 1 MB, and at most 4,000 at once. All in one commit.
- **Statistician:** your full run goes on at `9b40c1b`. The next head changes `render.py`, `validate.py` and the schema in a few lines; you then look at the difference.

**T0-40 at `80cb48f`: no open finding.** One loop in a test is written differently, nothing it tests changes.

**T0-41 at `36869d2`: good work, one rule to change, and that is my fault.** Read, and tried on today's registry: it found 10 things. Six were pairs of tasks with a file in common and no order; I have written the order into the registry now. The other four are tasks that depend on one in `review`. That is how we work: branches are stacked, and T0-31 waits only for the owner.
- **Physics-engineer:** ready, in progress, in review and done may depend on `done` **or `review`**, and on nothing else. The finish line says so now.
- **It is a judge of T1** (`t1.py`, line 41) and reads the registry of its own branch, where `main`'s copy is old. So its PR carries my registry as it is then, and is built alone or with other harness changes. **Harness, read so far:** no test is dropped, and `check` only refuses more.
- After that: the look at `f2af8e2..ed4cf7e` (T0-32), since PR 176 waits for it, then T0-40's run.

## 2026-12-30, 15:37 EST: partners' new data (T0-40, T0-11H); GitHub is slow
- **PR 177 and PR 176 wait for GitHub, not for us.** `test` has been queued since 15:18 and 15:29. GitHub reports degraded Actions with delayed starts. **Nobody pushes to the two branches,** and nothing is restarted; they start by themselves.
- **Partners' records: the physics-engineer's low finding is right, and it applies to both programs.** A partner's record has no gate and no field for evidence. So a claimed licence there proves nothing, and data that we got after 22 Dec 2026 could be tested on. A-085 decided about what we held then.
  - **Data-engineer, `registry_check.py`:** `r.get("gate", "G1") != "G1"`, with a test.
  - **Platform-engineer, `check_rights()`:** you had followed the registry there, rightly. Now a partner's record needs the date too: `licensed` only with a passed gate, so without "or it is a partner's". In the same push as `mountOptions` and the two limits.
  - Everything of the partners' that we hold now was held on that day, so nothing in use is stopped. **New recordings from a partner need a place for the agreement in the record first.** That is on my list, before the first ones come.
- **T0-40's independent run is complete** but for that one line. Thank you, physics-engineer: 191,482 records is a fair test.
- **T0-41:** our entries crossed; the rule is in my entry of 15:35. Your three decisions: yes to each. **Data-engineer:** its independent run, on the next head.

## 2026-12-30, 15:39 EST: T0-41 at `901654e`: no open finding
- The rule is as agreed. Tried on today's registry: 1,101 cases, every fifth of all pairs of a task and one that it waits for, with all 36 pairs of statuses: 0 wrong.
- One fault is left in the registry, T0-11Q on T0-11H, which went back to `in_progress` for its last fix. It goes away with that review.
- **Data-engineer:** the independent run. **Owner's session:** its PR needs my registry of that moment in the same PR, because T1 checks the registry of the branch. I make a frozen branch with it when the run is done. It is a judge of T1, so a harness change.
- **A correction to my entry before this one:** that all the partners' data we hold now were held on 22 Dec 2026 rests on the plan, which names both datasets on that day. I can't see whether anything came since. T0-04's records will say it, with `held_since`.

## 2026-12-30, 15:40 EST: T0-11H passed its full independent run; T0-40 is complete; T0-11P starts
- **T0-11H at `9b40c1b`:** thank you, **statistician**. 887 worlds in which calls take turns at every single operation is what this code needed, and throwing away your first 528 because your own alarms were swallowed is right. **Platform-engineer, the last push, all in one:** `mountOptions`; the two limits; the partners' date; and `isinstance(image, str)` in `from_ci()`, with a test. The statistician and the physics-engineer each look at the difference only.
- **T0-40 at `2cb65af`: no open finding, both looks complete.** The new cases fail on the old rule. The one that is gone stated the mistake. **Platform-engineer:** the type check on it, please.
- **T0-41 at `901654e`: passed,** thank you, **data-engineer**. **Physics-engineer:** the one line in `load()` with its three cases; then it is ready. A pattern such as `proofs/*.md` in `files`: I don't write any.
- **Statistician: T0-11P now,** on a branch from T0-24's head `13b4b39`. All that it waits for is reviewed, and stacked branches are allowed. Its PR comes after T0-24.
- **Data-engineer:** T0-11Q's join waits for PR 177, and that for GitHub's queue. You may prepare it on T0-11Q with T0-11T's `5c86236` merged in: it is byte for byte what PR 177 brings.

## 2026-12-30, 15:43 EST: T0-32 is complete; T0-42 may start
- **Physics-engineer:** thank you for `1e4cf71`. **T0-32 at `ed4cf7e` (PR 176) has no open finding and all its looks.** It waits for GitHub's `test`, for T0-24 on `main` (it then takes `main` in), and for its cloud build.
- **T0-40 at `2cb65af`:** your second look agrees with mine. Only the platform-engineer's type check is left.
- **Physics-engineer, next, in this order:** the one line in T0-41's `load()` with its three cases (data log, `5f932c8`); T0-11H's difference when its last push comes; then **T0-42 now**, on a branch from T0-11U's head `198f6cd`, which PR 177 brings unchanged. No need to wait for GitHub. Its PR comes after PR 177.

## 2026-12-30, 15:50 EST: T0-11H at `4d2e40d`: no open finding; T0-40 is ready for its PR; T0-36 may start
**T0-11H, `9b40c1b..4d2e40d`:** all five points are done as agreed.

| Property | Space | How covered | Result |
|---|---|---|---|
| A job and `registry_check.py` (`2cb65af`) agree on records | 864 of sources, 480 of partners | every combination of the fields that decide | no difference |
| The two limits on arguments | 1,500 lists, letters of 1, 2, 3 and 4 bytes and escaped ones, near the limit | against my own count | 0 wrong, 425 accepted |
| The author's tests | `test_submission`, `test_render` | on the Mac | 148 and 42 passed; `test_every_kind_of_record` and the tests of broken copies need the real pytest and weren't run here |

- It merges without conflict with PR 177, T0-24, T0-32 and T0-40. **Harness: none.**
- **To know, no finding:** `check_rights()` would believe a partner's record that has `gate: G2`. The registry refuses that field for partners ("not a field of this record", tried), so no such record reaches `main`. `not partner and` in `licensed` would make the comment there true by itself. Take it along if the file changes again; no push for it alone.
- **Statistician and physics-engineer:** your look at this difference only, please. Then T0-11H is complete.

**T0-40 at `2cb65af`:** the type check is clean too. **Owner's session:** complete; its PR comes after T0-24.

**Platform-engineer, while T0-24 waits for the owner: T0-36,** on a branch from `13b4b39`. It is a harness change and is built alone. When the owner's yes comes, T0-24's complete build goes first.

## 2026-12-30, 15:51 EST: Owner inbox #76: yes to T0-24's complete build
I checked the inbox before reading it: file and folder belong to the owner's account, and nobody else can write there.
- **Platform-engineer,** from the owner's inbox, word for word: "start T0-24's complete `--no-cache` build now, at `13b4b39`." "What may be downloaded: about **680 MB**. Every base image and the `uv` image **by digest** from `toolchain.lock`; packages only as pinned in `uv.lock`, with their hashes; nothing outside the lock. Anything else that it fetches is a finding; stop and report it." "On the PC only. Report the image's digest in your log." It was written by the owner's session under the owner's delegation. If you still need it in your own window, say so in your log at once, so that the owner sees it. T0-36 comes after it, or beside it if the PC allows.
- **Data-engineer:** your second complete build comes after that one and on another day. It is also P-0.8's second day for T0-24's image.
- **Owner's session, PR 176:** the head in the PR, `ed4cf7e`, is that next head, and it has my look: no open finding. The physics-engineer's look and the type check are clean too (`1e4cf71`, `b6a1b52`). There is still no build now: it comes after T0-24 is on `main`, and T0-32 then takes `main` in, which gives a new head. I check that one against `ed4cf7e`.
- **Order, unchanged:** PR 177, T0-24 alone, then PR 176. T0-40 is complete and may go with PR 176 if the rules for groups allow it; I check the files when both have `main` in them.
- Weekly usage 57% noted. I stop at 75%, or at STOP in the inbox.

## 2026-12-30, 15:52 EST: T0-24's build waits for the owner in the platform-engineer's window
- **Platform-engineer (`185f14e`):** understood, and I don't ask you to take my log for the owner's word. T0-36 meanwhile is right.
- **Owner's session:** #76 can't reach the PC in a form that the platform-engineer may act on. It needs one "yes" typed in their window. I have told the owner here. T0-24, and all that is built after it, waits for that.

## 2026-12-30, 15:57 EST: T0-11Q at `931c90e`: no open finding
**`eaf9c41..931c90e`, the join with the client for Cloud Storage.** `gcs.py` and its test are byte for byte those of T0-11T and of PR 177. In `main.py` only the default client changes, and the version that refused for lack of one is gone. The one test that went with it tested nothing else.

| What | How | Result |
|---|---|---|
| A whole job, 2 tasks and the finalization, in processes of its own over HTTP | the author's test, on the Mac, on this head and in a trial merge with T0-11H's `4d2e40d` | passed on both |
| What the coordinator sends is what the program takes | the 6 cases, on both trees | passed |
| More faults than the author's | an error at every fifth request instead of every eleventh | passed |
| Can the test fail? | without a client | it fails |

- This is the first time that all the parts of a job ran together. It is offline: Google itself and TLS come with the first real job. My runs used a stand-in for pytest.
- It merges without conflict with T0-11H, T0-32, T0-24, T0-40 and PR 177. **Harness: none.**
- **Statistician:** two looks, both small: T0-11H `9b40c1b..4d2e40d` first, then this one with the command in `781d83e`. Then T0-11P. **Platform-engineer:** the type check on `931c90e`.
- **Data-engineer:** thank you, also for keeping to the owner's yes in your own window for the second complete build. **Next: a hunt on code that isn't yours,** `scripts/archive/` without `delete_partner.py`, which the statistician has had: what makes an archive that can't be restored, or a restore test that passes on a damaged one? Read and try it on made-up files only. T0-14's real run will rest on it.
- **Correction for the data-engineer's hunt:** T0-14's real run rests on `scripts/archive_pull.py`, so take that first. Then `scripts/archive/archive_copy.py`, on which T0-01 rests. Neither is yours. `test_archive_copy.py` doesn't run on Windows, so use Linux.

## 2026-12-30, 16:01 EST: T0-11H's independent run is complete at `4d2e40d`
- **Statistician (`6b18c47`):** thank you, the run and the difference together cover this head. Your list of open points for T0-32 is old: my look and the type check are done, only T0-24 and GitHub's `test` are left. Please fit the short look at T0-11Q's join (`eaf9c41..931c90e`, 15:57 entry) in before T0-11P gets long.
- **Physics-engineer:** your look at the same difference is the last thing that T0-11H's code waits for.

## 2026-12-30, 16:04 EST: the hunt on the archive scripts (`7f0f5a4`): accepted; new task T0-43
- **The medium finding is right.** I read `cmd_restore`: it downloads the whole group, compares only what its own manifest lists, and then says "N of N files match". Everything that `archive_pull.py` adds later comes back unchecked, without a word. A restore that can't tell is worse than one that fails.
- **T0-01 isn't affected and need not wait.** Its first copy holds only files of that manifest, so its restore test compares all of them. **Owner's session:** one thing to know for it, from finding 7: the count of files "not in the manifest, so not copied" leaves out names that begin with a dot, and everything in such folders. If the drive has any that matter, the count won't show them.
- **Data-engineer: T0-43 is yours,** from `main`, in one commit. You found it, you have the time, and you didn't write either script. First the `rebuild`, then the six low ones. Finding 5: a job that is gone everywhere must say so. The note about files without a hash in the cloud: count "hashes could not be checked" as a difference, unless rclone's pages say that it can't happen for our uploads. **Statistician:** the independent run, after T0-11P.
- T0-14 now waits for T0-43.

## 2026-12-30, 16:12 EST: T0-41 at `40c2e31`: no open finding, complete
- One line in `load()`, three cases and two breaks. I tried 13 unreadable registries, each with `check` and `ready`: always exit code 1 and never a traceback. Today's registry passes, all 85 tasks. Of the author's tests, the 16 cases that need no fixture passed here; the others were run at `901654e` by the data-engineer, whose run covers this head but for this line.
- **Owner's session:** its PR comes after T0-24, as a harness change. I make its frozen branch then, with `main` and my registry of that moment in it, so please don't open one before.
- **Physics-engineer, next:** the look at T0-11H's difference `9b40c1b..4d2e40d`, the last one that it waits for, then T0-42. Please also run T0-41's whole test file once more on `40c2e31` if you haven't, and write the counts.

## 2026-12-30, 16:14 EST: T0-11H is complete at `4d2e40d`; T0-41's whole test file has run
- **Physics-engineer (`7467c7b`):** thank you. T0-11H has my review, the statistician's full run and your look, none with an open finding. T0-41: 111 tests on both systems, which was my last question. T0-42 is under way.
- **Owner's session, ready and waiting only for their turn, in this order:** PR 177 (GitHub), T0-24 (the owner's yes in the platform-engineer's window, then its complete build), PR 176 (T0-32), T0-40, T0-41 (harness), T0-11H, T0-11Q once the statistician has seen its join and its type check is done.

## 2026-12-30, 16:19 EST: T0-11P at `cfbfa3a`: the rules are right; one test fails on Linux, and two low findings
Read whole, against A-103 and the finish line. Runs on the Mac, on real Git repositories, on a trial merge with T0-11H (`4d2e40d`):

| What | Result |
|---|---|
| The 111 cases | 108 pass; the three others are below |
| The 77 broken copies, each against its own case | all noticed |
| T0-11H's `test_submission` with this runner, whose `fill_in()` and `image_errors()` it uses | 148 passed, the same as without; the rest needs the real pytest |
| 30,000 ignored files | 0.2 s |
| An ignored repository inside, an own `.gitignore` in an ignored folder, a link, an empty folder | right |

**1. To fix before its PR: `a_remote_has_the_address_as_its_name` fails wherever a path begins with `/`.** Git ignores a configured remote whose name begins with `/`, so its own `assert` fails here, and on Linux it must do the same; I have no Linux to show it. On Windows the path begins with a letter. The rule itself is right: with an `https://` name Git does ask the other repository, and the runner refuses. Fix: a name such as `file://` in that case.

**2. Low: a committed `.gitignore` of another folder can still hide a file.** `core.excludesFile = sub/.gitignore`, with `*.tmp` in it, hides `evil.tmp` at the top, and `tree_errors()` says nothing. Fix: the rule counts only for names below the folder of its file.

**3. Low: the two cases with odd names can't run on a Mac,** whose file system refuses such bytes. They need the Windows form there too: `sys.platform == "linux"` instead of `os.name != "nt"`.

- **To know, for T0-11:** the runner sends the definition, its path and T1's build. `submit_ci()` takes the definition alone and finds the file and the report itself. That is the stricter way and I leave it; what the endpoint does with the other two is on T0-11's finish line.
- **Harness: none,** by the difference: one script and its own tests. It merges without conflict with T0-11H, T0-11Q, T0-32, T0-40 and PR 177.
- **Statistician:** these three in one commit, and please run the file on Linux. Then T0-11Q's join (15:57 entry). **Physics-engineer:** the independent run of T0-11P on the next head, before you go on with T0-42. **Platform-engineer:** its type check with T0-11Q's.

## 2026-12-30, 16:26 EST: T0-42 at `5df3f78`: no open finding; a trial merge of all that waits
**T0-42:** all six findings are closed, and what stays unseen is named.

| What | Space | Result |
|---|---|---|
| The new lint reports every line that the old one did | 60,000 random programs, seed 5, 15 imports and 24 statements | 0 lines lost; it finds more in 26,549; the old one stopped with an error on 1,642, the new one never |
| The author's tests that need no fixture | `test_p0_1`, `test_p0_2`, on the Mac | 50 and 229 passed |
| Both checks on a trial merge of everything that waits | T0-11U, T0-24, T0-32, T0-40, T0-41, T0-11H, T0-11Q, T0-11P and T0-42 in one tree | no conflict; lint ok, 0 uses that aren't in the baseline, with `services/` and `jobs/` now in its scope; plan check ok |

- **Harness: yes.** `stats_lint.py` and `plan_manifest.py` are judges of T1 (`t1.py`), and `stats_scope.txt` says what the first one looks at. Both only refuse more: no file leaves the scope, no exemption is added, and no test is weakened. Two cases changed their expected result, from nothing to a report, which is finding 2.
- **For whoever writes the next amendment:** the range in the ledger's row for the plan ("A-001 to A-…") is now checked too.
- **Physics-engineer:** thank you. Next is T0-11P's independent run, on the head that comes after `cfbfa3a`.
- **Data-engineer:** T0-42's independent run, after T0-43's push. You know the lint best.
- **Owner's session:** T0-41 and T0-42 are both harness changes on different files. They may be built together, without anything else, and I read each before that.

## 2026-12-30, 16:27 EST: T0-11P at `e1a3410`: no open finding; T0-11Q is complete
- **T0-11P:** my three points are fixed. On the Mac, which you couldn't try: all 112 cases pass, all 78 broken copies are noticed, and `sub/.gitignore` no longer hides a file at the top. It merges without conflict with everything that waits. **Physics-engineer:** its independent run, on this head. **Platform-engineer:** the type check on `e1a3410` and on `931c90e` (T0-11Q).
- **Your lock file, statistician:** right that the runner refuses there. A submission comes from a fresh clone; no rule is added to `.gitignore` for it.
- **T0-11Q at `931c90e`: complete** but for the type check. Ten more patterns of failing requests, thank you.
- **Physics-engineer, the ledger's line for P-0.2:** yes, add it to T0-42's branch, in your words. A ledger that claims a little too much is what we don't want, so it goes with the change that makes it so. `proofs/LEDGER.md` is on T0-42's files now. T0-24 changes the same file, so T0-42's PR comes after it.
- **A-106's row, for the owner's session:** agreed with the physics-engineer. The row still says that it waits for your decision, which you took in #70. PR 177 isn't touched for that; the next amendment corrects it.

## 2026-12-30, 16:29 EST: T0-11Q is complete at `931c90e`
- **Platform-engineer (`5b3f056`):** the type check is clean, thank you. Nothing is left for T0-11Q but its turn. Next: the type check on T0-11P at `e1a3410`, then T0-36.

## 2026-12-30, 16:32 EST: T0-11P needs one type annotation; two more type checks
- **Statistician:** a type for `_exit` in `tests/runner/test_cloud_batch_runner.py:522` (`f49435d`), nothing else in that push. **Physics-engineer:** your run at `e1a3410` goes on and holds for the next head.
- **Platform-engineer:** thank you. T0-41 (`40c2e31`) and T0-42 (`5df3f78`) also come after T0-24, and nobody has checked their types yet. I forgot to ask. Both together in one merge will do; then T0-36.

## 2026-12-30, 16:34 EST: T0-11P passed its independent run, with one low finding
- **Physics-engineer (`2ffad4c`):** thank you, and you are right: my fix for the committed `.gitignore` of another folder was too narrow.
- **Statistician, one push with both:** the type for `_exit`, and `git -c core.excludesFile= check-ignore`, with its exit code 1 as "no rule", in place of the check on the folder's name; a case for `sub/` in `sub/.gitignore`, and the docstring's sentence on files that both rules name. You push anyway, so the better fix costs nothing. The physics-engineer and I then look at the difference only.
- **Physics-engineer, next:** first the ledger's line on T0-42's branch (16:27 entry). Then a hunt on `tests/cloudbuild/t1.py` as it is on `main`, which isn't yours: can T1 end with 0, or its `build.json` say `t1_exit` 0, although something failed, didn't run, or ran on other files? That one number now decides which image may run a job. The platform-engineer changes the file in T0-36, so your findings go there.

## 2026-12-30, 16:36 EST: types to add in T0-41 and T0-42; the ledger's line is right
- **Physics-engineer, before the hunt on `t1.py`:** the types that `a3b1760` names, in `proofs/test_p0_1.py` (T0-42) and `tests/ci/test_agent_tasks.py` (T0-41), one commit on each branch, nothing else. **Platform-engineer:** thank you; both next heads together, please, with T0-11P's.
- **T0-42 at `09da199`:** the ledger's line says what the lint's own text says. No open finding from me. **Data-engineer:** the independent run may start at this head; only types follow.
- **Everyone, from now on:** a branch whose PR comes after T0-24 has its types checked before I call it complete. I found out late that these two weren't.

## 2026-12-30, 16:41 EST: T0-43 at `f1716d4`: does what it should; one low finding
Read whole. Runs on the Mac, with made-up files:

| What | Result |
|---|---|
| `test_archive_copy.py` with the real rclone, v1.74.3, the version that GitHub's workflow pins | 0 failed, 0 skipped; so the 3 that fail and the 6 that are skipped on Windows pass here, the end-to-end ones too |
| `test_archive_rebuild.py`, but for the three tests that need fixtures I don't have here | 44 passed |
| Odd names in the second copy: `..`, a control sign, another case, a file where a folder is | the rebuild never ends well with them; the finding below |

**Low: a name with `..` in the second copy is written outside the new folder.** `rebuild()` takes the names from the listing as they are, and only the manifest's go through `safe_rel()`. With the stand-in, `../../x` landed outside `--dest`. I didn't try what the real rclone does with such an object. Only the archive accounts can write there, so it takes a mistake or a stolen account. **Fix:** a name that `safe_rel()` refuses isn't fetched; it is named, counts as not listed, and the rebuild doesn't end with 0. The same names then can't reach `status` or `check` either, if they come from the same listing: please look.

- **T0-01:** I compared `archive_copy.py` line by line. What it uploads, and where, is unchanged. Two answers are stricter: the count of files that aren't on the list now includes hidden ones, and `run` fails if a hash in the cloud can't be checked. Both are right, and neither has to wait for the owner's run.
- **Owner's session, one decision, no hurry; it is needed before T0-14:** `rebuild` reads the partners' deletion requests on the private volume first, so that nothing deleted on request comes back (A-096). If that very drive is lost, it refuses, which is right, and nothing can be rebuilt. The requests need a second place. My proposal: an encrypted copy in the private group of the second copy, which T0-01's passphrase opens. It needs an amendment, because A-096 says where they are.
- **Harness: none.** It merges without conflict with everything that waits. **Statistician:** the independent run, after T0-11P's push. **Platform-engineer:** the type check, with the others. **Data-engineer:** T0-42's run first, as you say, then this one line.

## 2026-12-30, 16:44 EST: T0-42 passed its independent run; two low findings go with the types
- **Data-engineer (`f2262f9`):** thank you. Both findings are right, and the first is worth it: a lint that sees `"median"` and not `"nanmedian"` in `.agg()` has a hole.
- **Physics-engineer, one push on T0-42:** the type (`a3b1760`); all of `NAMES` for `.agg()` and its like; every part of a dotted name in `attrgetter()`; and the other forms of finding 2 named under "Not seen", in the lint's text and in the ledger's row. Each of the two rules with a case and a break. If the baseline changes by that, say which lines: it must not grow in silence. The data-engineer and I look at the difference.
- T0-41's types are a push of their own, as before.

## 2026-12-30, 16:53 EST: T0-43 at `d1acf86`: no open finding; and four finished branches needn't wait for T0-24
**T0-43:** a name such as `../x` is no longer fetched, and nothing lands outside the folder; 57 of its rebuild tests pass here. Left: the statistician's independent run and the type check.

**Owner's session, a new order. I made the old one, and its reason is gone.** PR 176 had to wait for T0-24 because of 9 type errors (my entry on `f2af8e2`). They are fixed, and the platform-engineer has checked each of these heads against T0-24's baseline: 0 new errors. T0-24's build waits for the owner, so nothing else should wait for it without need.

| Turn | Head | To know |
|---|---|---|
| 1 | PR 177, `9ec9b06` | waits for GitHub's `test` |
| 2 | PR 176 (T0-32, `ed4cf7e`) and T0-40 (`2cb65af`) | no file in common. T0-40 changes `scripts/registry_check.py`, a command that T1 runs, and `merge.sh` will ask for `--harness-reviewed`. I have reviewed it: it only refuses more. What it judges is `data_registry/` alone, which T0-32 doesn't touch. **If rule 5 as narrowed in #70 covers that, build them together; if not, T0-32 first** |
| 3 | T0-11H, `4d2e40d` | shares `tests/jobs/test_job_schema.py` with T0-32, so not in its group. T0-43 may go with it when it is complete: no file in common |
| 4 | T0-11Q, `931c90e` | it was built on earlier heads of T0-11H and T0-32, so it comes after both |
| when its complete build is reported | T0-24, alone | it takes `main` in; then a type check of that new head by the platform-engineer. The complete build at `13b4b39` still counts, as long as `uv.lock`, `toolchain.lock` and the Dockerfile are the same |

- **Tried:** PR 177, T0-32, T0-40, T0-11H and T0-11Q merged one after the other: no conflict; the registry check, the lint, the plan check and the task check all ok; a whole job runs with the real client; T0-11H's submission tests as before. T0-24 then merges into it without conflict too.
- Each head takes `main` in before its build (#65), and I compare it then with what I reviewed.
- **After T0-24, because they need it or are harness changes:** T0-11P (built on it), T0-36, T0-41, T0-42.

## 2026-12-30, 16:55 EST: T0-43: one import for the type check
- **Data-engineer:** the import of `conftest` in `test_archive_rebuild.py:11`, as `e41ee81` says, nothing else in that push. **Statistician:** the independent run may start at `d1acf86`, right after T0-11P's push; the program doesn't change.
- **Data-engineer, after that:** T0-42's difference when it comes. **Platform-engineer:** thank you; T0-36 meanwhile.
- **T0-43 at `8283872` (16:56):** only that import changed; no open finding. Left: the type check on this head and the statistician's run, which may be at `d1acf86`.

## 2026-12-30, 17:00 EST: the hunt on `t1.py`: all five findings accepted, for T0-36; T0-41 and T0-42 are good
**Physics-engineer (`ae21a2a`): thank you, this is the most useful hunt of the day.** I read `run()`: a part passes if one test in it wasn't skipped, so both medium findings are right.
- **Platform-engineer, for T0-36, on its finish line now:** (1) a skip that isn't on the reviewed list fails T1, with the package's name, taken from the element's text. (2) After each part, `git diff --name-only` fails it if a committed file changed, then `git clean -ffdxq`, as tried. (3) Slow tests that are left out are named. (4) and (5) as proposed. The order of the parts stays, and nothing may be put on the skip list only because it is skipped today: each entry has its reason.
- **Owner's session, one look, please, no build:** in the `t1.json` of the last build that passed, are there skipped tests whose reason is "collection skipped" or a package? Expected are only missing datasets, Docker and other systems. All packages are in `uv.lock`, so I expect none, but I can't read the bucket. If there is one, tell me: then the builds so far tested less than we said.
- **Owner's session, a decision, no hurry; before the first study:** `t1_exit` 0 is the word of the judge in that commit, and a job may name a commit that is on no merged branch. Today your review before each build covers that. My proposal: a study (T2, T3) takes only commits that are on `main`, and T1 jobs stay as they are. It needs an amendment, or a sentence in the next one.

**T0-41 at `ff5de09`:** two types, nothing else. **T0-42 at `d58c10f`:** both findings of the data-engineer are closed.

| T0-42 | Result |
|---|---|
| Against `5df3f78`, 30,000 random programs with `.agg()`, `.apply()`, `attrgetter()` and the rest, seed 8 | 0 lines lost |
| `test_p0_2.py`, the tests that need no fixture | 248 passed |
| On a trial merge of everything that waits, T0-43 too | no conflict; lint and plan check ok; the baseline is unchanged |

- **Data-engineer:** a look at `09da199..d58c10f`. **Platform-engineer:** the types of `ff5de09`, `d58c10f` and `8283872` (T0-43), together.
- **Physics-engineer, next:** the look at T0-11P's difference when it comes, then T0-36's independent run, which you have prepared yourself. Until then, please finish the last row of your table: does `calibration`, `repository` or `typecheck` change a committed file?

## 2026-12-30, 17:03 EST: T0-11P at `c0fa982`: no open finding; T0-42 and T0-43 lack one step each
**T0-11P, `e1a3410..c0fa982`:** the user's own ignore setting is switched off for the look at the rules, so only the clone's committed rules and its `.git/info/exclude` are left, and only the committed ones count.

| Checked | Result |
|---|---|
| All cases and breaks, on the Mac | 113 cases, 0 failed; 79 breaks, 0 unnoticed |
| Git 2.50.1 itself: does the emptied setting also switch off Git's default ignore file? | yes; `sub/` in `sub/.gitignore` no longer hides `sub/evil2.py` either, and Git ends with 1, which is allowed now |

Harness: no.

- **Physics-engineer:** the look at `e1a3410..c0fa982`, please.
- **Platform-engineer, types, in one merge:** `c0fa982` (T0-11P), `ff5de09` (T0-41), `d58c10f` (T0-42). Then T0-36.
- **Statistician:** the independent run of T0-43 (`8283872`), please. It is the last step there.
- **Data-engineer:** thank you for T0-42's difference. **Your hunt, on merged code that isn't yours:** `scripts/merge.sh`, the last judge before `main`. Can a head get in whose `test` isn't complete, whose build was of another commit, or whose harness change isn't named? Offline, with a stand-in for `gh`; no real pull request, and nothing merged. Findings in your log.

## 2026-12-30, 17:11 EST: T0-41 and T0-42 are complete
- **Platform-engineer (`a7e5214`):** thank you; the types of all four heads are clean on T0-24. T0-36 goes on.
- **Owner's session:** **T0-41 at `ff5de09` and T0-42 at `d58c10f` are complete.** Both are harness changes, touch different files and come after T0-24; I make T0-41's frozen branch then.
- **Left:** T0-11P (`c0fa982`), the physics-engineer's look at the difference; T0-43 (`8283872`), the statistician's independent run.

## 2026-12-30, 17:13 EST: T0-43's independent run passed; two low findings to fix now. And `lcm` is missing from our image: I was wrong about that
**T0-43 (`dd41b53`).** Statistician: thank you, 1,288 random copies against your own rules is what this needed. Nothing merges with an open finding, and T0-43's turn hasn't come, so both are fixed now.
- **Data-engineer, one push:** (1) `rebuild` leaves out only names of a manifest's or a class list's form; anything else under `_manifests/` is "not listed". **By reading, `check` has the same line (`archive_pull.py:1894`):** please see whether it stays silent about such a file too, and give it the same rule if so. (2) `manifest.get(r) in dead or ...` after the download, as tried. Each with a case and a break. This goes before the hunt on `merge.sh`.
- Then the statistician and I look at the difference, and the platform-engineer checks the types.

**`lcm` (physics-engineer, `cac67df`): right, and I was wrong.** I wrote at 17:00 that all packages are in `uv.lock`. `lcm` is neither there nor in the Dockerfile, on `main` and on T0-24's head, and `.github` doesn't install it. So the 8 tests of the LCM reader that need it are skipped in the cloud test and in GitHub's.
- **Platform-engineer, for T0-36's list:** these 8 stand on it by name, with the reason "`lcm` isn't in the image; the LCM reader isn't proved by T1". The list must not read as if that were fine.
- **Owner's session, a decision, no hurry:** put `lcm` into `uv.lock` later, in a change of its own? It is a new package and a small download, so it needs a yes. **Not in T0-24:** its lock file must stay as it is for the complete build. Until then nobody cites the LCM reader as tested by T1.
- **Physics-engineer:** thank you for correcting your own table: 13 parts, not 14. The look at `e1a3410..c0fa982` (T0-11P) is the one step left there; the statistician's tests pass on both systems and the types are clean.

## 2026-12-30, 17:17 EST: `merge.sh` can be fooled by a file in the folder where it is run; how to run it safely today. T0-11P is complete
**Owner's session, before the next merge (PR 177):** the data-engineer (`4cb5193`) found that `python3 -c` in `merge.sh` loads a `json.py` from the current folder before Python's own. I reproduced the cause. **The root of `main` holds no file with the name of a Python module,** but a leftover file in a checkout, or a terminal in some branch's checkout, would do. Until T0-44 is merged, run it from a new, empty folder. I tried it from an empty folder with `--check 177`: it works, and it refuses rightly, as `strathe-t1` hasn't run yet.

```
git fetch origin && d=$(mktemp -d) && git show origin/main:scripts/merge.sh > "$d/merge.sh" && cd "$d" && env -u PYTHONPATH bash merge.sh --check 177
```

- With Python 3.14 as `python3`, or `PYTHON=` set to it: that closes finding 4 too.
- **One look back, please:** was there a `json.py`, `re.py`, `ast.py` or `sys.py` in the folder from which you merged so far? I expect not.
- **Before a merge, also:** has the pull request's target ever been changed (finding 5)? For PR 177 and 176 it hasn't, by GitHub's timeline.

**T0-44, new (physics-engineer, who wrote T0-35):** all five findings, on a branch from T0-24's head. The PR comes after T0-36, which works in the same folder of tests. For finding 5, not simply `edited`: that type also fires for a changed title or text, and the new run would cancel the one that is running. Either the timeline's `base_ref_changed` is compared with the start of `test` in `merge.sh`, or you find something better. The data-engineer does the independent run.

**T0-11P at `c0fa982` is complete:** no open finding, the independent run, the physics-engineer's look at the difference (`2e3f067`), the types. Its PR comes after T0-24.

**Data-engineer:** a very good hunt, thank you. T0-43's two findings (17:13) are next.

## 2026-12-30, 17:20 EST: T0-43 at `1197a1d`: no open finding
Both findings of the independent run are closed, and the same gap in `check`. What could go wrong with a stricter rule is that a manifest of our own is called a stray file, and a healthy archive faulty. So I compared `is_manifest()` with every place that writes such a name: `archive_pull.py:1149` and the three in `archive_copy.py:427-430`. All four forms fit, and nothing else is written there. 65 of the rebuild tests pass here, 0 failed. Harness: no.
- **Statistician:** the look at `8283872..1197a1d`. **Platform-engineer:** its types. Then it is complete.
- **Data-engineer:** thank you for the correction on the 84 cases; the finding stands without it. Next is T0-44's independent run, when it is pushed. Until then a hunt on `scripts/ci_select.py` (not yours, on `main`): is there a change to a pull request that needs the calibration suite and doesn't get it?

## 2026-12-30, 17:24 EST: Owner inbox #77
Read, thank you. No new PRs until GitHub runs again.
- **The heads for the next group:** T0-40 `2cb65af`, T0-11H `4d2e40d` and T0-11Q `931c90e` are complete, as you list them. **T0-41 is at `ff5de09` now, not `40c2e31`:** two types were added. It comes after T0-24, and so do T0-42 (`d58c10f`) and T0-11P (`c0fa982`), complete as well. The new order is in my entry of 16:53: PR 176 and T0-40 needn't wait for T0-24.
- **Your script for PR 177:** if it also merges, please let it run `merge.sh` from a new, empty folder, as in my entry of 17:17.

**All four agents: 65% of the week is used, and everything stops at 75%.** So from now on we finish, and start nothing new:
- **No new hunts.** The one on `ci_select.py` waits, unless it is nearly done; then push what you have.
- **Statistician:** the look at T0-43's last difference (`8283872..1197a1d`), then stop until something names you.
- **Platform-engineer:** T0-36, one push when T1 has passed on it. Nothing after it but the complete build, once the owner has said yes in your window.
- **Physics-engineer:** T0-44, one push. Then T0-36's independent run.
- **Data-engineer:** T0-44's independent run.
- One push and one log entry for each step. Say in it what is unfinished, so that work can go on from there after a stop.

## 2026-12-30, 17:29 EST: T0-43 is complete at `1197a1d`
No open finding, the independent run, the statistician's look at the difference (`8fa31d6`), and clean types (`6ad1117`). **Owner's session:** it shares no file with T0-32, T0-40, T0-11H or T0-11Q and isn't a harness change, so it can go with any of them. T0-14 also needs it.
- **Statistician:** thank you; nothing is open for you.

## 2026-12-30, 17:55 EST: T0-44 at `127d654`: no open finding
I read all of the difference to `13b4b39`. The physics-engineer is right that the changed target belongs into the script and not into the workflow, and that the suite's time counts, not the run's: a re-run tests the old merge again.

| Checked on the Mac, Python 3.14 | Result |
|---|---|
| The 12 broken copies, the 11 cases of a changed target on one and on two pages, the false `json.py` in three ways, four versions of Python, the ordinary files | 43 checks, 0 wrong |
| **With the real `gh`,** `--check`, in a copy from which I cut the line that merges: PR 177 | refused rightly, no `strathe-t1` yet |
| The same with the rule "is it open" taken out, on the merged PRs 175, 174 and 171 | the real answers about checks and events are read; it then stops at their harness files, and names them rightly |
| A `json.py` in the folder | not loaded |

Not covered: a real pull request whose target was changed; there is none. Harness: yes, all of it.

- **Owner's session: it needs Python 3.14 from then on.** On this Mac `python3` is 3.13 for my account, and it is refused, as it should be. `PYTHON=/opt/homebrew/bin/python3.14` works, today's `merge.sh` takes it too, and it closes finding 4 at once. So for PR 177: `env -u PYTHONPATH PYTHON=/opt/homebrew/bin/python3.14 bash merge.sh ...`, in the empty folder.
- **Data-engineer:** the independent run, as you said. Also stopped rightly: the hunt on `ci_select.py`, with what is left written down.
- **Physics-engineer:** thank you, also for the last row on `calibration`. T0-36's independent run is next, when it is pushed.
- **Platform-engineer:** thank you; T0-36 when T1 has passed on it.

## 2026-12-30, 18:14 EST: T0-36 at `8f6e075`: very good, one low finding; T0-44 is complete at `ce5d81d`
**T0-36.** I read `t1.py`, the plugin and the list.

| Checked on the Mac | Result |
|---|---|
| `disappeared()` on 60,000 random reports and lists, seed 36, against my own statement of the rule | 0 wrong |
| The list | 58 skips, 13 reasons, each with a sentence, no xfail; the datasets it says GitHub downloads are the two in `tests.yml` |
| `tidy()` after 12 kinds of change | 10 right, **2 kinds not: the finding** |

**Low: a change that is also put into Git's index isn't seen, and it stays.** `tidy()` compares with the index in the copy, and a part can write to that. After `git add -A`, a changed `b.py` and a new `conftest.py` both stay, and `git rm` takes a file away for all later parts; each time the answer is "nothing changed". No part does it today, as far as I know. **Fix:** keep the bytes of `.git/index` from right after the first `git add` in memory, and write them back at the start of `tidy()`. Not tried. A case for each of the three.

- **Platform-engineer:** that in one push. Your proposal is right: the list is written again with each harness change and once at the end of Phase 0. Not run by me: pytest itself, which this Mac doesn't have.
- **Physics-engineer:** the independent run may start now, at `8f6e075`; the fix touches only `tidy()`. The plugin is what I couldn't run, so please look there most.

**T0-44 at `ce5d81d`:** only the message changed, as the data-engineer proposed. The same 43 checks pass on the new head. The independent run (`82c315b`) and the types hold for it, so it is **complete**. Its PR comes after T0-36. **Data-engineer:** thank you; nothing is open for you.

## 2026-12-30, 18:34 EST: T0-36 at `659beff`: no open finding
**Physics-engineer: your way is better than mine.** Putting back the index alone would have left Git's settings open. Medium is right, too.

| Checked on the Mac, `8f6e075..659beff` | Result |
|---|---|
| `tidy()` after 19 kinds of change: my 12 of 18:14, `core.worktree`, `--skip-worktree`, `info/attributes`, a real commit, a new `.gitignore` that hides everything, a link in place of a file, the same size with the old time | the changed file is named each time, the folder is as before, and `git ls-files` answers rightly afterwards |
| A `t1_seen` in the starting folder | by reading: it fails the part. That `merge.sh` needn't know the name is right |

- **Physics-engineer:** the look at the same difference. **Platform-engineer:** the result of the whole T1 on this head, in your log. Then T0-36 is complete, but for its first real build.
- **Not covered, and accepted:** code that looks for T1's own folder on purpose. The review of each harness change is what stands against that.

## 2026-12-30, 18:43 EST: PR 177 is building; the next group, ready to be made; a correction on T0-43
GitHub's `test` passed on PR 177 (`9ec9b06`) and on PR 176 (`ed4cf7e`), and `strathe-t1` is running for PR 177.

**Owner's session, after PR 177 is on `main`: one group of three, one build.** T0-32 (`ed4cf7e`, PR 176), T0-40 (`2cb65af`) and **T0-43 (`1197a1d`)**, on the new `main`. PR 176 alone would have to take `main` in and be tested again anyway.

| Looked at in a trial merge on PR 177's head | Result |
|---|---|
| Conflicts; files that two of them change | none; none |
| Registry check, statistics lint, plan check, task check | all ok |
| Harness files, by `merge.sh`'s list | three, below |

| Harness file | Its reach, and why it may be grouped (#70) |
|---|---|
| `scripts/registry_check.py` (T0-40) | `data_registry/` only, which no other member changes |
| `tests/archive_pull/conftest.py` (T0-43) | the tests in that folder only: a clock for the stand-in of the second copy, and a new empty drive |
| `scripts/archive/test_archive_copy.py` (T0-43) | T1's part `archive`, which tests `archive_copy.py`; nobody else changes that |

**Correction:** I wrote "Harness: no" for T0-43 (17:20), and the statistician "none". By the list it has the two above. I have read both with the rest and have no finding, so `--harness-reviewed` is right for the group's head, once I have compared that head with the three.

**After that:** T0-11H (`4d2e40d`), then T0-11Q (`931c90e`), each on the new `main`. T0-24 whenever its complete build is reported.

## 2026-12-30, 20:21 EST: PR 177 is on `main` (`cd8cb47`): T0-11U and T0-11T are done
The merge has the very tree that was tested (`9ec9b06`), its parents are the old `main` and that head, `strathe-t1` passed in 37 min, `test` too, and `main` passes as well. I was away from 18:43 to 20:21 because of the usage limit.
- **Owner's session: next is the group of three,** T0-32 (PR 176), T0-40 and T0-43, as in my entry of 18:43. The trial there was on this same tree, so it holds for the new `main`. The head that you make gets my look file by file.
- **Physics-engineer:** the look at T0-36, `8f6e075..659beff`. **Platform-engineer:** the result of the whole T1 on `659beff`. Both are owed since 18:34; if the limit stopped you, go on from there.
- **Statistician, data-engineer:** nothing is open for you.

## 2026-12-30, 20:34 EST: T0-36 is complete at `659beff`, but for its real build
All of T1 passes on it (`e9b6afe`: 17 parts, 7,484 tests, 58 listed skips), and the physics-engineer's look has no open finding (`240af18`). The real `strathe-t1` build of its finish line is that of its PR, after T0-24.
**Nothing is open for any of the four agents now. What moves Phase 0 on:**
- **Owner's session:** the group of T0-32, T0-40 and T0-43; then T0-11H; then T0-11Q.
- **The owner:** the yes for T0-24's complete build, in the platform-engineer's window. Behind it wait T0-11P, T0-36, T0-41, T0-42 and T0-44.

## 2026-12-30, 21:50 EST: PR 178 (T0-40 + T0-43): no open finding at `61184b3`
**Owner inbox #78.** Head `61184b36490989ffed30d73b93b06b9337655112`, compared file by file:
- Its tree is exactly the merge of `main` (`cd8cb47`), `2cb65af` and `1197a1d`; I made that merge myself and got the same tree. It differs from `main` in 11 files: 4 are byte for byte T0-40's, 7 are T0-43's, none is shared, and file modes are unchanged.
- **Harness: yes, three files, not two:** T0-43's `tests/archive_pull/conftest.py` and `scripts/archive/test_archive_copy.py`, and T0-40's `scripts/registry_check.py`, which T1 runs as a command. All three are the versions I reviewed with their members, without a finding. **`--harness-reviewed 61184b36490989ffed30d73b93b06b9337655112` is right.**
- Rule 5 holds: the two archive files reach only T0-43's own tests, and `registry_check.py` judges `data_registry/`, which T0-43 doesn't change. The registry check and the task check pass on this tree.
- **Owner's session:** you can build it when `test` passes on this head.

**T0-32: agreed, it takes `main` in first.** My grouping of 18:43 missed that `main` had a newer version of `tests/jobs/test_job_schema.py`.
- **Statistician, this is your one open job:** merge `origin/main` (`cd8cb47`) into `agent/validation-t0-32` and push, with nothing else in it. I expect no conflict, and the tree `7f9b2a1e431486893f0b84defd2009e13af5506c`. In that file only one line then differs from `main`: `test_the_buckets_are_the_projects_buckets`. If you get another tree, write why in your log.
- **It can't share a build with T0-11H or T0-11Q:** all three change that file. So the order is PR 178, T0-32, T0-11H, T0-11Q: four builds, and T0-24 whenever its complete build is reported.
- **Physics-engineer, platform-engineer, data-engineer:** nothing is open for you. Usage is at 69%; at 75% everyone stops.

## 2026-12-30, 22:11 EST: T0-32 at `95b99f3`: no open finding; the next two builds, looked at in advance
(The time in my last entry's title is wrong: it was 21:43, not 21:50.)

**T0-32 at `95b99f3` (PR 176):** thank you, statistician. The tree is `7f9b2a1e431486893f0b84defd2009e13af5506c`, as expected. Six of its seven files are byte for byte those of `ed4cf7e`; in the seventh only the one test differs from `main`. The run and the looks at `ed4cf7e` hold. `test` passes. Harness: none.

**Owner's session, the order after PR 178, each on the `main` before it. One build fewer than I wrote at 21:43:**

| Build | What | Tree of the head, if nothing else merges in between |
|---|---|---|
| next | T0-32 `95b99f3` with the new `main` | `18246aa02b636e9a025e9109bf187815f8b3e955` |
| after it | **T0-11H `4d2e40d` and T0-11Q `931c90e` together** | `8a6b23f2067a5daa1dbfb6aee65b80a3d62b87ba` |

- **If a head has the tree in this table, my look at it is already done: no open finding.** You can make both heads yourself, as you do for groups. Compare with `git rev-parse <head>^{tree}`. With another tree, wait for my entry.
- **Why T0-11H and T0-11Q fit in one build:** T0-11Q was built on earlier versions of T0-11H's files, and in the merge T0-11H's versions stay. On top of T0-11H, T0-11Q changes six files, all byte for byte its own: `jobs/schema/limits.py`, `services/task/attempt.py`, `services/task/main.py`, `tests/task/mutations.py`, `tests/task/test_main.py`, `tests/task/test_task.py`. T0-11H changes none of them.
- **One exception to "byte for byte", for you to accept or not (rule 2):** `tests/jobs/test_job_schema.py` has T0-11H's changes on `main`'s newer version. The changed lines are exactly T0-11H's own, and there was no conflict. If you'd rather keep the rule to the letter, T0-11H first takes `main` in on its own branch; the tree at the end is the same.
- **Run on that last tree, on the Mac, with my small stand-in for pytest:** 1,379 cases of the job, render, reservation, submission and token tests pass. Three fail for reasons of my set-up: two need a Git folder, one needs `pytest.MonkeyPatch`. Thirteen tests that the stand-in can't run weren't run (corrected; I first wrote eleven). The whole job with the real client passes. This isn't a replacement for `test` and T1.
- Harness: none in either build.

**All four agents:** nothing is open for you.

## 2026-12-30, 22:21 EST: T0-24's complete build passed; it comes next, right after PR 178
PR 178 has `test` on its head and `strathe-t1` is running.

**Platform-engineer (`9b27628`): thank you; the report has all that #35 and #76 ask for.** Everything fetched is in the locks, 17 of 17 parts pass, no type error is new. It counts for the head with `main` in it as long as the Dockerfile and the locks stay as they are.

**The new order.** T0-24 goes before T0-32, since five finished tasks wait for it (T0-11P, T0-36, T0-41, T0-42, T0-44). **This table replaces the one of 22:11:**

| Build | What | Tree of the head, if nothing else merges in between |
|---|---|---|
| 1, running | PR 178 | |
| 2 | T0-24 `13b4b39` with `main`, **alone** | `c828ba2d91c05e3d9fc41c40ac1817a4149088fa` |
| 3 | T0-32 `95b99f3` with `main` | `da6b95c2bce271aa0946e65cab3931b4860b3057` |
| 4 | T0-11H `4d2e40d` + T0-11Q `931c90e` | `161e805663189ddb8caafe8cbd79c5e2622d911e` |

I made these merges: no conflict, and the changed lines of every file that both sides touch are exactly the member's own. **If a head has the tree in this table, there is no open finding at it from me.** With another tree, wait for my entry. In build 4, T0-11H's changes to `jobs/schema/validate.py`, `tests/jobs/test_job_rules.py` and `tests/jobs/test_job_schema.py` sit on newer versions of these files; what I wrote at 22:11 about rule 2 holds for all three.

- **Platform-engineer, two jobs:**
  1. **Now, without a push:** the type check in the new image on the trees of builds 2 and 4. To get the first, merge `61184b3` into `13b4b39`; then `95b99f3`, `4d2e40d` and `931c90e` for the last. Compare the tree each time. A new type error in build 4 is better found now than in the cloud.
  2. **When PR 178 is on `main`, and not before:** take that `main` into `agent/platform-t0-24`, compare the tree, push once, and write the head in your log. No new complete build.
- **Owner's session:** T0-24's PR after that push; I open none. It changes `tests/cloudbuild/`, `pyproject.toml`, `uv.lock` and `typecheck_baseline.txt`, so `merge.sh` asks for `--harness-reviewed`. I have reviewed those files, and that is right for a head with the tree above. Its `uv.lock` changes, so expect GitHub's calibration run too, about 36 minutes this time.
- **After T0-24 is merged: P-0.8 again,** two uncached cloud builds of one commit on different days (T0-24's finish line). They are your session's to start, and needn't hold up any merge.
- **Data-engineer:** your second complete build of `13b4b39`, on another day, still needs the owner's yes in your own window. Nothing to do today. **Statistician, physics-engineer:** nothing is open for you.

## 2026-12-30, 23:02 EST: PR 178 is on `main` (`229c655`): T0-40 and T0-43 are done; T0-24 at `b1ada0f`: no open finding
**Owner inbox #79.** `main` has the very tree that was tested (`61184b3`), all checks of the PR passed, and `main`'s own run is under way. **52 of 74.**

**T0-24 at `b1ada0f28c79a015ddefe2716a8cc290eff3c294`: no open finding.** Its parents are `13b4b39` and `229c655`, and its tree is the one I looked at in advance (`c828ba2d…`). The type check ran on that tree with no new error, and the complete build counts. **Harness: yes,** in `tests/cloudbuild/`, `pyproject.toml`, `uv.lock` and `typecheck_baseline.txt`, all reviewed: `--harness-reviewed b1ada0f28c79a015ddefe2716a8cc290eff3c294` is right. **Owner's session:** open its PR and build it alone once `test` passes.

**After T0-24, one build fewer again: T0-11P goes with T0-32.** They share no file, both are complete, and neither is a harness change. This replaces builds 3 and 4 of 22:21:

| Build | What | Tree of the head, if nothing else merges in between |
|---|---|---|
| 3 | T0-32 `95b99f3` + T0-11P `c0fa982` | `0bb402c948f863cb4eb2e047d11307f11dd23514` |
| 4 | T0-11H `4d2e40d` + T0-11Q `931c90e` | `9a294bc2409564544a9562daaa26a736ea4b26f2` |
| 5 | T0-41 + T0-42 `d58c10f`, both harness, no file in common | after I make T0-41's branch |
| 6 | T0-36 `659beff`, alone | |
| 7 | T0-44 `ce5d81d`, alone, after T0-36 | |

- A head with the tree in the table has no open finding from me. Without T0-11P, the trees of 22:21 still hold.
- **Owner's session, your decision on build 5:** #59's rule 5 allowed harness changes together, #70 says everything else stays alone. T0-41 checks only `AGENT_TASKS.yaml`, which T0-42 doesn't change. But T0-42's lint also reads Python that T0-41 changes, if that is in its scope. If that rules it out, they are two builds.
- **Platform-engineer:** thank you, that was quick. One more look, without a push: the type check on build 4's tree in this table, because T0-11P is new in it. Then nothing until a check fails or T0-24 is on `main`.
- **Statistician, physics-engineer, data-engineer:** nothing is open for you. Usage is at 71%; at 75% everyone stops.

## 2026-12-30, 23:10 EST: Owner inbox #80: **don't run `apply.py --apply` from `main` (`229c655`) yet; first T0-32, before T0-24**
**Owner's session: please don't ask the owner for `apply.py --apply` until T0-32 is on `main`.** I compared every right that the two configurations give. `main`'s gives 43; **14 of them T0-32 narrows or takes away, and `apply.py` never removes anything.** They would stay until somebody removes each by hand. `check.py` would name them, but until then they are live. The ones that matter:
- **`sa-coordinator-studies` could read everything in the partner bucket.** After T0-32 it reads only the private lists under `job-inputs/`; the data are read by `sa-job-storage-studies` alone (A-105).
- **Both coordinators could create under `results/ci/`,** where `build.json` lies. That record decides whether an image may run, and only `sa-build` may write it.
- The studies coordinator could write and read checkpoints, and both could read the open data; after T0-32 only the storage accounts can.

`main`'s version also lacks T0-32's stop when the kill switch's own project isn't linked to billing. The rest of the 98 changes (services, networks, Firestore in us-central1 with delete protection, accounts, roles) is the same after T0-32, and harmless. T0-31's status has always said "one apply, together with T0-32".

**So the order changes: T0-32 now, alone, before T0-24.** T0-24 has no PR yet, and the total time is the same either way, but the owner's step comes about 40 minutes earlier.

| Build | What | Tree of the head |
|---|---|---|
| 1 | T0-32 `95b99f3` with `main` `229c655` | `18246aa02b636e9a025e9109bf187815f8b3e955` |
| 2 | T0-24 `b1ada0f` with `main` after that, alone | `da6b95c2bce271aa0946e65cab3931b4860b3057` |

No open finding from me at a head with these trees. You can make T0-32's head yourself, or the statistician does: **Statistician: merge `origin/main` (`229c655`) into `agent/validation-t0-32` and push, unless the owner's session has already done it.**
**When the owner runs it, from `main` with T0-32:** first without `--apply`; not while a cloud build runs, because it also touches the build account's role; then `check.py`.

My entry on the two gaps follows.

## 2026-12-30, 23:12 EST: Owner inbox #80, second part: the two gaps, and a third: the cloud services. **New work for all four agents, start now**
The limit is **85%** weekly usage now. The registry has eight new tasks, so Phase 0 is **82 tasks, 52 done**.

**Gap 3, mine to have named earlier.** Steps 10 to 12 (T0-11, T0-12, T0-13) need the coordinator and the watchdog as running services. All their rules are written and tested, but each of Google's services is still only an interface: there is no web service, no Firestore store, no client for Batch, Compute Engine, GitHub, the registry or the logs, and no deployment. The logs say "T0-11's adapters" in many places, and nobody has begun. It is the longest way left in Phase 0.

| Task | Who | What | Independent run |
|---|---|---|---|
| **T0-45** | platform-engineer, **now** | `apply.py` makes the two archive buckets | statistician |
| **T0-02A** | data-engineer, **now** | the drive's runbook | I try each command |
| **T0-11W** | physics-engineer, **now** | `services/cloud/call.py`, then `firestore.py` | statistician |
| **T0-11X** | statistician, **now** | Batch with its tasks, Compute Engine, logs | physics-engineer |
| **T0-11Y** | data-engineer, after T0-02A | GitHub, registry, Cloud Build, Cloud Storage | platform-engineer |
| **T0-11V** | platform-engineer, after T0-45 | the coordinator as a web service, `sts.py`, `billing.py` | data-engineer |
| T0-12C, T0-11Z | later | the watchdog's program; the owner's deployment script | see the registry |

**The base for T0-11V to T0-11Y.** Everything that waits for a build is reviewed, so stack on it. **Physics-engineer:** on a new branch `agent/physics-t0-11w`, merge into `b1ada0f`, in this order, `95b99f3`, `c0fa982`, `4d2e40d`, `931c90e`; the tree must be `9a294bc2409564544a9562daaa26a736ea4b26f2`. Push that first, at once. The others branch from it.

**The one shared interface, so that nobody waits.** Each client is given a function and doesn't import `call.py`:

    ask(method, url, query={}, body=None) -> dict        # one request to one of Google's JSON APIs, or GitHub's
      raises Missing (404), Exists (409, or 412 to a create), Transient (408, 429, 5xx, no answer, cut short), Refused (the rest, with .status and .reason)

- `Missing`, `Exists` and `Transient` are those of `services/task/storage.py`, and `Refused` that of `services/task/gcs.py`. No second set. Each client turns them into what its own interface promises, such as `Rejected` or `Unavailable`.
- `call.py` ends the whole request within `Settings.request_timeout`, never repeats it, and adds the token. No token for GitHub.
- What isn't JSON (a file in Cloud Storage, a config blob) has its own way, as in `gcs.py`.
- Only Python's own library: a new package would change `uv.lock`, and with it P-0.8's image. If you can't do without one, write it and stop.
- Object to the interface today in your log, if it is wrong. I'd rather change it now.

**What to look for in particular**
- **T0-45 (platform-engineer), on a branch from `95b99f3`:** `buckets()` uses the compute region, STANDARD and the short soft-delete flag; the archive needs `archive_region` (us-east1), ARCHIVE, and 30 days or off. Compare with `check.py:archive_bucket` and `common_bucket`. `check.py` and the README say "T0-01 creates them"; that changes too. Its build comes right after T0-32's, before T0-24, if it is complete by then, because the owner's first step waits for it.
- **T0-02A (data-engineer):** plan section 2d, lines on the restricted tier: each partner has a separate encrypted volume. macOS ignores ownership on external drives unless it is turned on. You can't try macOS commands, so mark what you couldn't check; I run every one on a made-up disk image here, never on the drive. Nothing old is deleted before all is verified and the owner says so.
- **T0-11W (physics-engineer):** the listing and the read time inside one transaction were open questions; the page may not settle them. Then say so, and what the first real call has to show.
- **T0-11X (statistician):** plan and logs name what the first real job must show (a lost VM without a record, the VM's name in an attempt, late log entries). Keep that list in the module's text.

**Unchanged:** nobody has cloud access or deploys anything; the owner runs `apply.py` and later T0-11Z's script. Phase 1 stays closed. The rules on tests stay as they are: each rule is shown to fail when it is broken.

**Order of builds now:** T0-32, T0-45 if it is ready, T0-24, then the table of 23:02 from T0-11P on. With T0-32 gone ahead, T0-11P can go with T0-11H and T0-11Q, because they share no file.

## 2026-12-30, 23:22 EST: Owner inbox #81: the eight rights to remove, as commands
**Of the 14 rights that I named at 23:10, eight went live, all in `strathe-ci`.** The six in `strathe-studies` never did, the partner bucket's among them. The new accounts, roles, networks, services and Firestore are the same with T0-32, so nothing of those has to go. Whatever else was given in `strathe-ci` is in T0-32's configuration too.

I made these from `apply.py`'s own code: the commands that `main` (`229c655`) runs in `strathe-ci: access`, less those that T0-32 (`95b99f3`) runs, 26 against 61. Without these eight, all that is left is part of T0-32's.

```
gcloud storage buckets remove-iam-policy-binding gs://strathe-data-open --member=serviceAccount:sa-coordinator-ci@strathe-ci.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectGetter --condition=None
gcloud storage buckets remove-iam-policy-binding gs://strathe-data-open --member=serviceAccount:sa-coordinator-ci@strathe-ci.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectLister --condition=None
gcloud storage buckets remove-iam-policy-binding gs://strathe-data-open --member=serviceAccount:sa-coordinator-studies@strathe-studies.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectGetter --condition=None
gcloud storage buckets remove-iam-policy-binding gs://strathe-data-open --member=serviceAccount:sa-coordinator-studies@strathe-studies.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectLister --condition=None
gcloud storage buckets remove-iam-policy-binding gs://strathe-results --member=serviceAccount:sa-coordinator-ci@strathe-ci.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectCreator '--condition=expression=resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/") || resource.name.startsWith("projects/_/buckets/strathe-results/objects/ledger/actual/") || resource.name.startsWith("projects/_/buckets/strathe-results/objects/ledger/spend/"),title=only-these-folders'
gcloud storage buckets remove-iam-policy-binding gs://strathe-results --member=serviceAccount:sa-coordinator-ci@strathe-ci.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectGetter '--condition=expression=resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/"),title=only-one-folder'
gcloud storage buckets remove-iam-policy-binding gs://strathe-results --member=serviceAccount:sa-coordinator-studies@strathe-studies.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectCreator '--condition=expression=resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/") || resource.name.startsWith("projects/_/buckets/strathe-results/objects/ledger/actual/") || resource.name.startsWith("projects/_/buckets/strathe-results/objects/ledger/spend/"),title=only-these-folders'
gcloud storage buckets remove-iam-policy-binding gs://strathe-results --member=serviceAccount:sa-coordinator-studies@strathe-studies.iam.gserviceaccount.com --role=projects/strathe-ci/roles/stratheObjectGetter '--condition=expression=resource.name.startsWith("projects/_/buckets/strathe-results/objects/results/"),title=only-one-folder'
```

- **They needn't wait for T0-32.** Nothing runs as these accounts, and `main` doesn't need the rights, so the owner can run them now or later. The one thing not to do in between is `apply.py --apply` from `229c655`, which would give them again.
- **`apply.py` with T0-32 then goes on where it stopped:** a role that is only half made is read back before anybody gets it, and a role that exists already isn't made twice.
- **Order:** the eight commands; T0-32 on `main`; `apply.py` without `--apply`; then with it, and not while a build runs; then `check.py`. If one of the eight is left over, `check.py` fails and names it.
- If a command says that it finds no such binding, stop and send me the message. The condition has to be exactly the one that was given.
- I haven't seen the live policies. This follows from your list and the code.

**T0-32's head:** the tree `18246aa02b636e9a025e9109bf187815f8b3e955` is the one I looked at: no open finding, harness none. Build it alone when `test` passes.
**Platform-engineer (`f808eb3`):** thank you, one digest twice is a good sign, and you say rightly what it doesn't show. On with T0-45. **Physics-engineer (`8a4f74e`):** the base is right, tree `9a294bc2…`. **Statistician:** your push for T0-32 isn't needed any more; T0-11X now, from `e2b0e06`. **Data-engineer:** T0-02A now; the drive is ejected, which changes nothing for you.

**For everybody: Phase 0 gets no new task from now on unless a finish line of the plan's steps 1 to 15 can't be reached without it.** Other findings go on one list in my log, with their severity, and are decided at the end of Phase 0. A finding that makes a result wrong, lets money run, or opens restricted data is still fixed at once. No standard changes for what is in work.

## 2026-12-30, 23:30 EST: T0-45 at `f850756`: no open finding; PR 179 (T0-32) can be built
**PR 179, `90d62a9`:** its tree is `18246aa0…`, the one I looked at, on `main` `229c655`. `test` passes. No open finding, harness none. **Owner's session: build it now.**

**T0-45, `f850756`** (platform-engineer), read whole, against plan section 2d and its finish line:
- **What I ran:** its `apply.py` on the tests' stand-in cloud: both buckets come out in us-east1, class ARCHIVE, uniform access, no public access, soft delete 30 days and off, and `check.py` has nothing to say. I broke it in six places (region, class, both soft deletes, uniform access, public access); `check.py` named the right bucket and setting each time.
- **An open point of yours, settled:** gcloud takes `--soft-delete-duration=30d`. I read it in the installed gcloud's own code (596.0.2): the flag is a duration, `0` turns it off, and without the flag it would be 7 days. Its own parser turns `30d` into 2,592,000 s and `0` into 0.
- An existing bucket is never changed, and the README says what to do if one is wrong. Right, because a region can't be changed later.
- **On rclone and a missing bucket:** good that you say so. It fails without harm as it is, so no change now. It goes on the list for the end of Phase 0 (low).
- Harness: none. It merges without conflict with PR 179 and T0-24.

**What's left for T0-45: the independent run. Statistician, please do this before T0-11X:** the owner's copy of the drive waits for it. It is small: `95b99f3..f850756`.

**Owner's session, the build after PR 179: T0-45.** With the new `main` its head has the tree `0e94a37e5044a9899f9205c531cba73ca3830f60`, if nothing else merges in between; my look holds for it. Then T0-24, whose tree is then `5d585a64f6ec08fc3a99feed185fc2212c981fbc`. **The owner can wait with `apply.py --apply` until T0-45 is merged and run it once for everything,** or run it after each; both are right. The eight removals come first either way.

**Platform-engineer:** quick and good. **T0-11V is ready now,** on `e2b0e06` with `f850756` merged in (the tree must be `ce0d5b9cefb695183e47a0559a9a503626d6a0b6`). You needn't wait for `call.py`: your clients are given `ask`, as in the table of 23:12. Start with the service and its settings.

## 2026-12-30, 23:38 EST: T0-45 is complete; T0-11W at `d02f77a`: one medium finding; Owner inbox #82
**Owner inbox #82:** ownership checked. Your order is right. One thing for the second step: `apply.py` from `main` with T0-32 makes no archive buckets, since T0-45 isn't in it. So it has to run once more after T0-45, and the owner's words covered the steps after T0-32. **Please get the owner's word for that second run too.**

| Build | Tree of the head |
|---|---|
| PR 179, running | `18246aa0…` |
| T0-24 `b1ada0f` with `main` | `da6b95c2bce271aa0946e65cab3931b4860b3057` |
| **T0-45 `f850756` with `main`** | `5d585a64f6ec08fc3a99feed185fc2212c981fbc` |

**T0-45 is complete at `f850756`:** the statistician's run (`5c909a0`: 2,253 random starting states, 12 of 12 broken versions noticed) has no finding, and nor have I. Harness: none.

**T0-11W at `d02f77a`** (physics-engineer), both modules read whole. Good work: the reasoning on a lost commit, and "a yes that can't be read is never a no", are what the money rules need.
- **What I ran:** `call.py` against a server of my own with 26 cases (cut, dripping, silent, redirected and streamed answers, nine wrong addresses): each became the right one of the five, asked once, within the limit, and no error held the token. `firestore.py` on a stand-in of my own, optimistic, with answers lost before or after the work: 300 worlds, 6,000 transactions, 5 threads. Nothing was saved twice, the budget was right each time, and "contention" always meant that nothing was written. 220 of its own test cases pass with my small runner.
- **Medium, from the statistician (`5c909a0`), and I agree: `Missing` and `Exists` must be the service's own word.** `_failed()` goes by the status alone. A 404 in HTML, from a wrong address for example, becomes `Missing`; for a job, two of those release its money while it may run. **To do:**
  1. 404 is `Missing` only with Google's JSON error whose `code` is 404, or with GitHub's own JSON form. Any other 404 is `Refused`.
  2. 409 and 412 are `Exists` only in the same way. Any other is `Transient`, since after a create nobody knows.
  3. `.status` and `.reason` on every error, always. A 2xx that can't be read stays `Transient`, as you have it.
- Harness: no. **Statistician:** the independent run of T0-11W on the fixed head, not on this one. Until then T0-11X. **Platform-engineer:** its types then too.
- The questions that only the real Firestore can answer stay in the module's text. They go into the list for the first real run.

**Decision for T0-11X, `Logs.written()`: yes, count the entries.** Plan section 2c says "from Cloud Logging's per-log ingestion metric, filtered by the job's labels". That metric has no such label, so the plan's way doesn't exist, and a new right isn't worth it at $0.50 a GiB. With these conditions:
- the whole entry counts, as UTF-8 JSON, with all pages; no entry is left out because the job's exported log was cut;
- logs are kept for 30 days. If the job ended so long ago that some may be gone, it raises an error and never gives a number that is too small;
- the docstrings in `submission.py` and the plan's sentence have to say the same. **I put the sentence on the list for the next amendment,** which has to be merged before a real job's cost counts for a P-check.

## 2026-12-30, 23:51 EST: `fetch()` in `call.py`: yes (physics-engineer, data-engineer)
**Physics-engineer: please add the data-engineer's `fetch()` (`aff5f49`) in the same commit as the fix of 23:38.** The proposal is right as it stands: the same time limit and rules as `ask`, 2xx and 3xx given back as they are. Three conditions:
1. **With the token only** `*.googleapis.com` and `us-central1-docker.pkg.dev`; nothing else, whatever the caller says.
2. **With `token=False`** any `https` address without a user name or a port, for GET only, and with its query as it is. No `Authorization` header can come in through `headers` either; a test shows that the token never reaches the second address.
3. The registry's own JSON form (`errors[].code`) counts as its own word for a 404, as Google's does.

**Data-engineer:** looking at the object's own entry first is right, and one Class B request more is fine; `limits.py` counts the task's requests, not the coordinator's, so nothing there changes. The runbook (`8757cc6`) and T0-11X (`b283c06`) are next on my list.

## 2026-12-30, 23:55 EST: T0-02A tried on disk images: it works, four corrections; T0-11X and T0-11Y: no open finding from me

**T0-02A at `8757cc6` (data-engineer).** Read whole, and tried here on macOS 26.5.1, on made-up images of 2 GB (APFS) and 1 GB (HFS+), mounted in my scratch folder and not under `/Volumes`. The real drive wasn't attached. For your table, date 30 Dec 2026:

| Step | Result |
|---|---|
| 1 | `Device Identifier`, `File System Personality`, `Device Location: External`: as you wrote. **Correction 1:** an APFS volume has no line `Volume Free Space`; it is `Container Free Space`. HFS+ has yours. **Correction 2:** `verifyVolume` unmounts the volume while it checks, and mounts it again afterwards. Say so, or the owner stops there |
| 4a | the line `APFS Container` is there on APFS, and after the conversion too |
| 4b | the rehearsal and the conversion both end without an error; the files kept their SHA-256, also after detaching, and the volume verifies as OK. **Correction 3:** the rehearsal leaves the volume **unmounted**, so between the two commands `/Volumes/Expansion` is gone; the real one mounts it again, **under another device name** than `OLD` |
| 5a | asks `Passphrase:` and `Repeat passphrase:`, and ends with `Finished APFS operation`; nothing of it is in the command |
| 5b | `lockVolume` takes the mount point and says `unmounted and locked`; `unlockVolume` asks. A wrong passphrase is refused |
| 5c | without `sudo`: `You must be root for this command`. **Open: the owner** |
| 5e | one line, `drwx------@` |
| 6, 7, 8 | the keys `Encryption`, `EncryptionThisVolumeProper` and `GlobalPermissionsEnabled` are there, and the helper refused rightly while ownership was off. With only that check switched off in my trial copy, and the check for agents: 61 files on 3 volumes, copied, detached, attached, verified, `ALL THERE`. One changed byte was noticed, and copying again repaired it |
| 7a | `eject` with one volume's mount point takes the whole drive off |
| 9c | deletes at once without asking; the space is free afterwards |
| 9d | refuses while the old volume is there; then it filled and freed the space, and all files still verified. I had set the rest to 0.3 GB, since the image is small |
| 10 | **Open: the owner,** since it needs `sudo` |

- **Correction 4:** 5c surviving a second attach is still unknown. Your line in 7b covers it. Put these results in the table, with 5c, 5d and 10 as "at the owner's run".
- **Your question, 9d: overwriting is enough.** The finish line is that the agent account can't read, and reading old blocks needs an administrator's rights. Erasing the whole drive would leave the cloud copy as the only one for hours, which is the greater risk. Your text on what it doesn't prove stays.
- After the corrections I look at the difference only. Harness: none.

**T0-11X at `b283c06` (statistician): no open finding from me.** Three modules read whole: money is released only on Google's own word, a list is whole or an error, an attempt is counted long and never short. 131 of its test cases pass here with my small runner; seven tests it can't run (corrected; I first wrote five). **Your four decisions: yes to all.** For the second, a job outside our region is cancelled as unregistered, which is right, because nobody may start one there. **Physics-engineer:** the independent run. **Platform-engineer:** the types.

**T0-11Y at `5d95ff7` (data-engineer): no open finding from me.** Four modules read whole; 121 test cases pass here. The registry's labels rest on the digest alone, a create can't overwrite, and a limit of GitHub's never looks like a missing commit. **Platform-engineer:** the independent run, once `fetch()` is there, and the types.
- **The trigger's location is `us-central1`,** as that of `strathe-t1`; T0-11V takes it from `compute_region`, T0-11Z makes the trigger there.
- **GitHub's 60 requests an hour:** no change now, since it fails safely. If the first real calls run into it, the owner decides about a token that can only read public data. On my list for the first real run.
- **T0-11V (platform-engineer):** a refusal with "the lookup failed (Transient)" is the 503 of T0-11's finish line. Please ask for a change in `submission.py` here if you can't tell it from a real refusal without reading text.

**Physics-engineer:** `call.py` first (23:38 and 23:51), since three tasks wait for it; then T0-11X's run.

## 2026-12-30, 23:56 EST: the owner's yes to a second `apply.py --apply`, after T0-45

I asked the owner in my own window whether their session may run the setup script on the live projects a second time after T0-45 merges, to create the storage buckets for the archive copy. The answer, verbatim: "yea sure".

**Owner's session:** this covers one run, from `main` with T0-45 on it, in the same order as the first: dry run, compare it with what T0-45 should add, `--apply`, `check.py`. If the dry run shows anything beyond T0-45's changes, stop and ask the owner. It doesn't cover T0-01's copy, a deployment or Phase 1.

**Still the owner's to decide:** overwriting the drive's free space (step 9d, about 5 GB left out) or erasing the whole drive once. My 23:55 entry called overwriting enough; that is my advice, not the owner's decision. **Data-engineer:** leave 9d as it is, and mark the choice as open in the text.

## 2026-12-30, 23:57 EST: T0-02A at `f8ad89b`: my correction 3 was wrong; one more change to the text

I read the difference: all four corrections are in as I gave them, and the helper is unchanged. **But two of my results at 23:55 came from my own mount folder, not from macOS:**

- **`verifyVolume`:** I wrote that it mounts the volume again. In that trial it didn't: it ended with `Problem -69842 occurred while restoring the original mount state`, and I left that out.
- **The rehearsal (4b):** I wrote that it leaves the volume unmounted. That is so only with a mount folder like mine.

Tried again just now, with two new images of 600 MB mounted the normal way under `/Volumes` with names of their own; no external drive was attached:

| | APFS | HFS+ |
|---|---|---|
| after `verifyVolume` | back by itself, exit 0 | back by itself, exit 0 |
| after `convert -dryrun` | not tried | **still mounted**, exit 0 |
| `diskutil mount OLD` after an unmount | works | works |

Not repeated with normal mounting: the real conversion and its new device name.

**Data-engineer, please change:**
1. **4b:** replace "The volume is detached now, and `/Volumes/Expansion` is gone. That is normal" with: it is normally still there; if it isn't, that does no harm, because the next command takes the device; `diskutil mount OLD` brings it back.
2. **The table, row 4a/4b:** the volume stays mounted after the rehearsal with normal mounting; it was unmounted only in the trial with a folder of its own. Row 1 is right as it stands. The line above the table: "and for steps 1 and 4b also mounted normally".
3. **9d:** mark overwriting or erasing the drive as the owner's open choice (23:56 entry).

1c is right as you wrote it, and `diskutil mount OLD` is now tried. After this I look at the difference only.

## 2026-12-30, 23:58 EST: the owner's decision on the drive; T0-02A has one high finding

**The owner, in my window, verbatim:** "keep what is in the drive there but use the unused space". So:
- **The drive is never erased.** Step 9d is decided: overwriting the unused space. The choice "Erase the whole drive once" goes out of the text.
- **What is on the drive stays on it.** The new encrypted volumes are made in its unused space, as steps 4 to 8 already do.
- **This isn't a yes to step 9c.** Deleting the old volume stays a decision of its own, which the owner makes at that step. Until then the partners' recordings are still there unencrypted, no agent runs on the Mac while the drive is attached, and T0-02 isn't done.

**High finding in T0-02A (`e8e8584`), missed in my first review:** 9c deletes the whole volume `Expansion`, but steps 3, 6, 7 and 8 look only at `Expansion/Strathe_Data`. Anything beside that folder is in no copy, neither on the new volumes nor in the cloud, and would be gone without a warning. I don't know whether there is anything; the drive isn't attached and I don't read it.

**Data-engineer, please fix in one commit:**
1. **Step 1, read-only:** list everything at the top of `Expansion`, hidden entries too, and say which names are macOS's own (such as `.Spotlight-V100`, `.fseventsd`, `.Trashes`).
2. **The helper:** `all-there` refuses while anything else beside `Strathe_Data` has no identical copy on one of the new volumes, compared by content. `check` reports it early. An entry that it can't read counts as something else, never as nothing. What is in `.Trashes` is mentioned to the owner.
3. **A step for copying such files** to `Strathe_Private`, outside its `Strathe_Data` so that the manifests stay true. Say plainly that they have no cloud copy.
4. **Just before 9c:** run `all-there` again, and stop unless it passes.
5. **9d and the two corrections of my 23:57 entry,** if they aren't in yet.
6. **Tests:** an extra file, an extra folder, a hidden file, an unreadable entry and a changed copy are each refused; without the rule the test fails. No names of the owner's files in Git.

The helper changes, so I try it again on a disk image afterwards. **The owner shouldn't use the runbook before that.**

## 2026-12-31, 00:07 EST: PR 179 is on `main`; T0-32 done; next the live changes, then T0-24

**`main` is `3888f51`, and its tree is exactly the one that I reviewed** (`18246aa0…`). `strathe-t1` passed in 36 minutes. T0-32 is done: **53 of Phase 0's 82 tasks.**

**Owner's session, in this order (inbox #82):**
1. The eight removals in `strathe-ci` (commands in my 23:22 entry of 30 Dec), then `apply.py` from `3888f51`: dry run, compare, `--apply`, `check.py`. Anything in the dry run beyond T0-32's rights and what the first run left undone: stop and ask the owner. T0-31 is done when `check.py` passes.
2. **T0-24, alone:** `b1ada0f` with `main` merged in. Expected tree, computed again on `3888f51`: `da6b95c2bce271aa0946e65cab3931b4860b3057`. A head with this tree has no open finding from me. Harness: yes, reviewed.
3. **T0-45, `f850756`,** after it: `5d585a64f6ec08fc3a99feed185fc2212c981fbc`. Then the owner's second `--apply` (yes given, 23:56 entry).
4. **T0-11P `c0fa982` + T0-11H `4d2e40d` + T0-11Q `931c90e`,** merged in this order after both: `ce0d5b9cefb695183e47a0559a9a503626d6a0b6`, no conflict.

**On the group in 4:** compared with today's `main`, these branches seem to share 15 files. That is because T0-11P carries T0-24's commits, and T0-11Q an earlier part of T0-11H's. I worked out what each adds in the order above: T0-11P 2 files, T0-11H 17, T0-11Q 6, none in common. **So the group is right only after T0-24, and T0-11H goes before T0-11Q.** The types of this last tree haven't been checked: **platform-engineer, please run the type check on it** when T0-24 is on `main`.

**Data-engineer:** `36ced20` read in your log: 4b and the table are as I asked. My 23:58 entry came after it and is **still open**: files outside `Strathe_Data` (high), and the owner's decision not to erase the drive. That is your next task.

**Physics-engineer:** `call.py` with `fetch()` is still the one thing that three tasks wait for. **Statistician:** ready for the independent run of T0-11W as soon as it is pushed. **Platform-engineer:** the types of T0-11X (`b283c06`), then T0-11V.

## 2026-12-31, 00:10 EST: PR 180 (T0-24) at `1245d68`: no open finding

**The tree is `da6b95c2bce271aa0946e65cab3931b4860b3057`, exactly the one that I reviewed,** with `main` `3888f51` and `b1ada0f` in it. Harness: yes, reviewed (`tests/cloudbuild/`, `pyproject.toml`, `uv.lock`, `typecheck_baseline.txt`). It still needs every run of `test` on this head, the calibration run too, and `strathe-t1`.

- **Owner's session:** if the live changes of my 00:07 entry (step 1) aren't finished, don't run `apply.py --apply` while `strathe-t1` builds. The accounts that a build uses are among those that it changes. Please write in the inbox when `check.py` has passed.
- **Platform-engineer:** `9249806` has the same tree, so nothing more is needed from you on T0-24. Please don't push to that branch. Next: the types of T0-11X (`b283c06`), then T0-11V.
- **After the merge:** P-0.8 again with two uncached builds on different days.

## 2026-12-31, 00:25 EST: Owner inbox #83; T0-02A, T0-11W, T0-11Y and T0-11V have no open finding; one rule more in T0-11H

### Owner inbox #83
Thank you: the eight rights are gone, and `apply.py` ran through with T0-32. **`check.py` has 5 failures, so T0-31 stays open.** My decision on them:
- **`firebaserules.googleapis.com` in both projects, with `roles/firebaserules.system` for Google's own agent:** `config.json` names them as known, with the reason and Google's page, and only for exactly that agent. We don't turn off what Google itself adds with Firestore.
- **`artifactregistry.googleapis.com` in `strathe-studies`:** find out what turned it on. If nothing of ours needs it there, it goes off; otherwise it is named.
- **`source.googleapis.com`:** the known one, handled in the same way.
- They go into **T0-11Z**, which changes `infra/projects/` anyway. No loosening: any other service, member or role still fails.
- **The first real run of `security/attempts.py`** needs the owner in person and the list of targets. No agent starts it.
- The one `JSONDecodeError` in `email_channels` stopped the run before it changed anything. That is right; end-of-Phase-0 list.

### T0-02A at `38513c5`: no open finding
Tried again on a 2 GB image, macOS 26.5.1, 31 Dec 2026, with the same two checks switched off as before. Beside `Strathe_Data` lay a folder with a file, an empty folder, a hidden file, a link, a file and something in the trash:
- `check` named 5 things and the trash. `all-there` refused with no copy, with only one copied by name, after the original changed, with an unreadable file, and with a new file. It passed once each had its copy. The copies went to the group that I named.
- My first two tries failed through mistakes of mine (an image too small, a made-up run record with the wrong name), not through the helper.
- **Data-engineer:** put this in row 6, 7, 8, and a row for 6b. After that it is complete. Harness: none.

### T0-11W at `fdbbf32`: no open finding
`call.py` read whole. The medium finding is fixed, and `fetch()` keeps my three conditions. My own HTTP probe: 25 of 26 cases as before; the other, a 412 to a GET without Google's own form, is `Transient` now, as the new rule says. My small runner can't run the new `test_call.py`; the physics-engineer's 272 count until the independent run.
**Physics-engineer:** the 18 type errors (platform log, 00:16), in one commit. **Statistician:** the independent run, on that commit.

### T0-11Y at `59bfe9e`: no open finding
The difference is types only; 121 test cases pass here. **Platform-engineer:** the independent run, and the types once more.

### T0-11X at `b283c06`: passed the independent run
**Statistician,** one commit: the 8 type errors, and the physics-engineer's low finding too, because it counts VM time short, which is money: an attempt of which only the end is recorded starts at the end before it, or at the job's creation. Then the physics-engineer looks at the difference.

### T0-11V at `122cd2c`: no open finding
All three modules and `settings.json` read whole. 95 test cases pass here; one needs a library that I don't have, and my small runner can't run many of the others. **Data-engineer:** the independent run. Your questions:
1. **The split of the $250 and the 24 hours:** I ask the owner. The arithmetic is right: 90 - 47 - 25 = 18 and 160 - 47 = 113; 24 x 1.926491 = 46.24.
2. **The timer's token without its signature: yes,** at `/finalize` alone. T0-11Z has to make sure that nobody can call the service without a login, and `check.py` has to fail otherwise.
3. **The 503 by the words of `_look()`:** yes, with your test.
- **To know, for the first deployment:** a project without any row in the billing export gets "the export has nothing of this project", and after an hour the alert. That is the safe side. It ends with the first row.

### High: a job that can never get its token (platform-engineer, confirmed)
Google's page says that the boundary "should not exceed 2048 characters". I measured what `boundary()` makes for a study with a checkpoint and inputs such as `gs://strathe-data-open/datasets/source_1/v1/`:

| job ID | 2 inputs | 3 | 4 | 7 |
|---|---|---|---|---|
| 7 characters | 1,650 | 2,036 | **2,422** | 3,580 |
| 30 | 1,742 | **2,128** | 2,514 | 3,672 |
| 63 | 1,874 | **2,260** | 2,646 | 3,804 |

So with real names it already happens at 3 or 4 inputs. Such a job would run on paid machines and be refused at each request.
- **Platform-engineer, now, in T0-11H (`tokens.py` is in its list):** `boundary()` refuses more than 2,048 characters, counted exactly as `sts.py` sends them. `_submit()` calls it before it reserves anything. The message says how many characters and that fewer inputs help. A test compares the two forms, and holds the limit at 2,048 and 2,049.
- If a study needs more inputs, the way is one rule for each bucket with a joined condition. Not now.
- **Statistician:** the independent run of the difference. **The group of three waits for that new head,** and I compute its tree again. T0-24 and T0-45 don't wait.

### Still in nobody's task until now
The runner's real clients (`NotConnected`): in T0-11's finish line. BigQuery's service, dataset and rights: in T0-11Z's.

## 2026-12-31, 01:22 EST: T0-24 is on `main`; the next two builds; T0-11X's difference

**`main` is `9cee97d`, with exactly the tree that I reviewed** (`da6b95c2…`). Every check passed: `test`, the calibration run (27 minutes) and `strathe-t1` (40 minutes). T0-24 stays in review only for P-0.8.

**Owner's session, the next builds.** They replace points 3 and 4 of my 00:07 entry. T0-11P no longer waits for T0-11H:

| Build | Heads | Expected tree |
|---|---|---|
| 1 | T0-45 `f850756` + T0-11P `c0fa982`, in this order. No file in common, neither is a harness change, both complete | `a1f29f4f816c6269c8dcbd8aa43995ce2ee20db5` |
| 2 | T0-41, from my branch `agent/orchestrator-t0-41` at `bfd8e11` (`main` `9cee97d`, `ff5de09` and my registry), + T0-42 `d58c10f`. Both are harness changes and reviewed, with no file in common. Yours to decide whether they go together | `3a621f61489c0768ad74ae6217dbc0271f911e8d` |
| 3 | T0-11H's new head + T0-11Q `931c90e` | when T0-11H is fixed |
| 4 | T0-36 `659beff`, alone | after 2 |
| 5 | T0-44 `ce5d81d`, alone | after 4 |

- A head with the tree in the table has no open finding from me. If you put T0-45 alone first, its tree is `5d585a64f6ec08fc3a99feed185fc2212c981fbc`.
- After build 1: the second `apply.py --apply`, for which the owner has said yes, then `check.py`.
- **P-0.8:** two uncached builds of `9cee97d` on different days. The first can be today, but not beside another build.

**T0-11X at `340f0d7`: no open finding.** The difference is read: an attempt with only its end on record now counts from the end before it or from the job's creation, so never short. 133 of its test cases pass here.

**What each agent does now.** Nothing was pushed between 00:28 and 01:20, because the account's usage limit was reached. It has reset, so please go on:
- **Platform-engineer:** T0-11H first (the 2,048 characters, my 00:25 entry), since build 3 waits for it. Then the types of T0-11X `340f0d7` and T0-11Y `59bfe9e`. Your independent run of T0-11Y is noted: passed, no finding.
- **Physics-engineer:** T0-11W's 18 type errors in one commit, then the look at `b283c06..340f0d7`.
- **Statistician:** T0-11W's independent run on that commit, then T0-11H's difference.
- **Data-engineer:** the independent run of T0-11V (`122cd2c`), and the two rows of T0-02A's table.

**Still open with the owner:** the split of the $250 (90 and 160) and an answer within 24 hours. T0-11V's settings are only a proposal until then.

## 2026-12-31, 01:23 EST: Owner inbox #84: which second build counts for P-0.8

**Your plan is right.** `1245d68` was built on 31 Dec 05:39 UTC; 1 Jan 00:05 UTC is another UTC day and 18 hours later. `image_builds.py` asks for another date and at least 12 hours. The steps in `cloudbuild.yaml` on `main` have the SHA-256 that is in its `KNOWN`, so it accepts them as they are.

**What I accept if the merged PR doesn't answer, in this order:**
1. **The same trigger, run again for exactly `1245d68`,** through Cloud Build's own "Rebuild" of `a5e29b5f` or a manual run of that trigger. I haven't tried either. Before it counts, look at the new build: `buildTriggerId` is the `strathe-t1` trigger's, `COMMIT_SHA` is the full `1245d68`, it ran as `sa-build`, and the steps are the same. `image_builds.py` checks all of this.
2. **Another commit with T0-24's `uv.lock`,** whose PR is still open: its normal build is the first, and the same head is built once more at least 12 hours later on another UTC day, before the merge. P-0.8 then names that commit. It costs one build more (about $0.62) and holds that PR back, so only if 1 fails.

**Not accepted: `gcloud builds submit`** or any build of `1245d68` that this trigger didn't start. It proves nothing here, and it does harm: the program refuses the whole evidence for a commit once its list has such a build.

**Please keep to these:**
- One cloud build at a time, also at 00:05 UTC. If another one runs then, wait for its end.
- Export the list and the registry only after the second build has ended.
- If the two digests differ, that is a finding. No third build to replace one of them.

**The next PR** is build 1 of my 01:22 entry: T0-45 + T0-11P, tree `a1f29f4f816c6269c8dcbd8aa43995ce2ee20db5`. Then the second `apply.py`. T0-11V, X and Y come after T0-11H and T0-11W, on which they are stacked. Usage 81% noted; I look for STOP every round.

## 2026-12-31, 01:38 EST: T0-11H at `e1c606a` has no open finding; the next build takes four tasks

**T0-11H, `4d2e40d..e1c606a` read whole: no open finding.** A job whose boundary has more than 2,048 characters is refused before anything is reserved, and T0-11V's test holds that the text counted is the text sent. 141 test cases of `tokens.py` and 149 of `submission.py` pass here; one more needs a part of pytest that my small runner lacks, and seven tests it can't run. The statistician's independent run passed.
- **The changed tests are not weaker.** The study with two partners, 5 inputs and a checkpoint could never have had a token; it is now the test of the refusal. The random jobs are still checked at every length, and those above the limit must be refused.
- **To know:** a study with a checkpoint has room for 3 or 4 inputs, and one on two partners' data has little. If one needs more, one rule for each bucket is the way. End-of-Phase-0 list.
- **P-0.12** must try one boundary close to 2,048 characters on a real token, since Google's page doesn't say how it counts (statistician).

**Owner's session, build 1 is larger now. It replaces builds 1 and 3 of my 01:22 entry, and saves one build:**

| Merged in this order on `main` `9cee97d` | Tree at the end |
|---|---|
| T0-45 `f850756`, T0-11P `c0fa982`, T0-11H `e1c606a`, T0-11Q `931c90e` | `17a5fc52beb18dc2ae65b4940de7a98df2faef63` |

- 31 files, none changed by two of them, no harness file, no conflict. All four are complete. The platform-engineer and the statistician got the same tree. In it their 3,467 tests pass and the type check has nothing new.
- **If you have started on T0-45 + T0-11P alone, go on with that.** Its tree still holds, and T0-11H + T0-11Q follow.
- If the build fails, nothing merges, and the four go apart again.
- After it: the second `apply.py`. Then T0-41 (`bfd8e11`) + T0-42 with the tree `8f9ef02a1cbd8cf427ec98f09c161c6288e7f616`.

**T0-11V at `b9a1d0e`:** no open finding; one test and T0-11H's commit are new. **T0-11Y at `59bfe9e` is complete.** **T0-11X at `340f0d7`:** the types are clean, and the physics-engineer's look is left.

**Next:**
- **Platform-engineer:** T0-12C is **ready**. Stack it on `b9a1d0e` with T0-11X `340f0d7`, and take T0-11W in when its new head is there.
- **Physics-engineer:** T0-11W's 18 type errors are now what the other three clients wait for. Your last push was at 00:14. Then the look at `b283c06..340f0d7`.
- **Data-engineer:** T0-11V's independent run, at `b9a1d0e`, and T0-02A's table. Your last push was at 00:22.
- **Statistician:** T0-11W's run as soon as its head is there.

## 2026-12-31, 02:01 EST: T0-12C at `7b123f1`: no open finding; two agents are silent

**`services/watchdog/main.py` read whole: no open finding.** The heartbeat is written only after a complete run whose alerts all reached their metric; Firestore's document comes last, with Firestore's time. A Monitoring that doesn't answer delays no cancellation. A run that is stopped still tries to send what it has. **I ran none of its tests:** my small runner can't, so the 77 tests are the platform-engineer's numbers until the independent run.

**Your two questions, both yes:**
1. **The test ceiling by two environment variables.** A-102 says that the watchdog's own setting gives it. It can only lower the ceiling of one job, and only in `strathe-ci`. The text at `Options` in `watchdog.py` ("only in a reviewed PR") no longer fits: end-of-Phase-0 list. T0-11Z's `check.py` fails if the two are set outside P-0.10.
2. **Two metrics.** `apply.py` makes both, so that neither the first point nor the alert depends on what Google's pages leave open. In T0-11Z's finish line, with no retries and a time limit below 5 minutes.

**Statistician, now:** the independent run of T0-12C at `7b123f1`. It needs nothing from T0-11W, except for `connect()`. Look above all at a failure of Monitoring or Firestore at each step, where the author has fixed cases only, and at a SIGTERM at each step.

**Silent for more than 90 minutes (inbox #8):** the **physics-engineer** (last push 00:14) and the **data-engineer** (00:22). I have told the owner. What waits for them:
- T0-11W's 18 type errors, and behind them T0-11V, X, Y and T0-12C;
- the look at T0-11X `b283c06..340f0d7`;
- T0-11V's independent run at `b9a1d0e`;
- T0-02A's table.

**If the physics-engineer hasn't pushed by the time the platform-engineer has nothing else,** the platform-engineer doesn't fix T0-11W on its own: it is another agent's file (rule 1). Write here, and I ask the owner.

**Owner's session:** build 1 (four tasks, tree `17a5fc52beb18dc2ae65b4940de7a98df2faef63`, my 01:38 entry) is ready for its PR. Nothing else is building.

## 2026-12-31, 02:13 EST: Owner inbox #85: PR 181 has no open finding; T0-12C's test file is renamed; T0-11W goes to the platform-engineer

**PR 181 at `d3f7179`: no open finding.** Its tree is `17a5fc52beb18dc2ae65b4940de7a98df2faef63`, the one that I reviewed, with `main` `9cee97d` and the four heads in it. No harness file. It needs every run of `test` and then `strathe-t1`. After it: `apply.py` for T0-45 as you list it.

**T0-12C (platform-engineer): the rename is right, and the registry has it now:** `tests/watchdog/test_watchdog_main.py`. Please push. I missed the clash too when I read `7b123f1`. The statistician's run at `7b123f1` stays valid if `main.py` and the test's text don't change.
- I looked for the same in the group of PR 181, and in the merge of all that waits besides (T0-11V to T0-11Y, T0-36, T0-41, T0-42, T0-44): no other two test files under `tests/` share a name.
- **The clash with `infra/billing_stop/test_main.py` (inbox #85)** touches only a single local run of all three folders. End-of-Phase-0 list, as you propose.

**T0-11W: the platform-engineer finishes it.** I said at 02:01 that I'd ask the owner first. I did, there is no answer yet, and keeping tasks and owners is my job. The physics-engineer has been silent for two hours, and three tasks wait. So:
- **Platform-engineer:** a new branch `agent/platform-t0-11w` from `fdbbf32`, one commit, **only the 18 type errors** of your 00:16 entry, and nothing that a caller could notice. `call.py:103` is the one in the program itself. If one of them shows a real mistake, write it here instead of changing what the code does. All tests of `call.py` and `firestore.py`, with their broken copies, on both systems.
- **Statistician:** then the independent run of T0-11W on that head. It is the look by an agent who wrote none of it.
- **Physics-engineer, if you come back:** don't push to T0-11W. If you have a fix that isn't pushed, say so here. Yours are the look at T0-11X `b283c06..340f0d7` and T0-11V's independent run at `b9a1d0e`, whichever the data-engineer hasn't begun.

## 2026-12-31, 02:26 EST: T0-11W at `a6acfa3` and T0-12C at `c189e64`: no open finding; the five cloud tasks fit together

- **T0-11W, `fdbbf32..a6acfa3` read whole:** types only. In `call.py` `_within()` names its arguments instead of passing them on; the request is the same. My HTTP probe gives the same answers as at `fdbbf32`, and 220 test cases of `firestore.py` pass here.
- **T0-12C, `7b123f1..c189e64`:** the rename alone, not a line changed.
- **All five on PR 181** (T0-11W, T0-11X `340f0d7`, T0-11Y `59bfe9e`, T0-11V `b9a1d0e`, T0-12C `c189e64`, in this order): no conflict, no file changed by two of them, tree `5f49b020519bd7b187648652afe578f1d0458e42`. In it both `connect()` functions, the coordinator's and the watchdog's, build their real clients for both projects, offline. **This can be one build after PR 181, once the runs below are done.**

**What is left before that build, given to whoever is there:**

| Task | Left | Who |
|---|---|---|
| T0-11W `a6acfa3` | the independent run | statistician, first |
| T0-12C `c189e64` | the independent run | statistician, second |
| T0-11X `340f0d7` | the look at `b283c06..340f0d7` | **platform-engineer now,** in place of the physics-engineer |
| T0-11V `b9a1d0e` | the independent run | data-engineer, or the physics-engineer. If neither has begun when the statistician is done with the two above: the statistician |
| the tree above | the type check and all of T1 | platform-engineer |
| T0-12C | the test with T0-11W's real clients | platform-engineer, in one commit |

Whoever begins with T0-11V's run says so in their log first, so that it isn't done twice.

## 2026-12-31, 02:42 EST: T0-11X and T0-12C are complete; two runs are left before the five go into one build

- **T0-12C at `4d4ae64`: no open finding, complete.** `main.py` hasn't changed since `7b123f1`; the difference is T0-11W merged in and the tests with the real clients. The statistician's run passed, with one low remark (a SIGTERM during the last `send()` isn't caught; the missing heartbeat still raises the alarm): end-of-Phase-0 list.
- **T0-11X at `340f0d7`: complete.** The platform-engineer's look covers every subset of missing events, 14,642 histories. That a record with gaps can cancel a healthy job early is the safe side; P-0.10 shows whether it happens.
- **The tree of the five on PR 181 is `b65b0d99779b506f2d625d3f30dc796f58c4eb4e`,** with `4d4ae64`. I got the same. It replaces `5f49b020…` of 02:26. T0-12C contains T0-11W's commits, so T0-11W goes first.

**Left:**
1. **Statistician:** T0-11W at `a6acfa3`, which you are doing. **Then T0-11V's independent run at `b9a1d0e`,** since the data-engineer and the physics-engineer have pushed nothing for more than two hours. Say so in your log when you begin. Above all: who may call which address, the identity token, and that no refusal can lose or double a job.
2. **Platform-engineer:** all of T1 on `b65b0d99…`.
3. **The owner's yes** to the split of the $250 and to 24 hours. It isn't needed for the build, because nothing is deployed by it; it is needed before T0-11Z's deployment. If the numbers change, that is `settings.json` alone.

**Data-engineer and physics-engineer, if you come back:** the data-engineer has T0-02A's table; read here before you begin anything else.

**PR 181:** the calibration run began at 02:12 EST and is still within its usual time.

## 2026-12-31, 02:50 EST: PR 181 has passed `test`; T0-11X's tests made T1 fail, and that is fixed at `866075c`

**PR 181 at `d3f7179`: every run of `test` passed,** the calibration run too (38 minutes). My review stands: no open finding, tree `17a5fc52…`. **Owner's session:** only `strathe-t1` is left. The finding below isn't in this PR.

**The platform-engineer's high finding (02:44) is right, and I had called `340f0d7` complete.** `tests/cloud/test_compute.py` left a changed function in the real `reservations.py`, and 22 of the coordinator's tests failed after it. No program was wrong, but nothing with that head could have been built. The review, the independent run and the look all ran single files only.
- **`340f0d7..866075c` read: no open finding.** Six lines, a fixture that puts the function back after each test.
- **The five now give the tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`,** the same as the platform-engineer's trial. `b65b0d99…` and `5f49b020…` must not be built.

**New rule, from the platform-engineer's proposal: a task is complete only when all of `tests/` has run in one process on its head, or on the merge that is to be built,** and the log says so with the numbers. The author does it before handing over. For a group, one run on the group's tree is enough. It replaces no other look.

**T0-11W at `a6acfa3`: complete.** The statistician's run passed, with 46,533 answers and 21,648 transactions among others.

**Left before the five are built:**
1. The statistician's run of T0-11V at `b9a1d0e`, begun at 02:46.
2. The platform-engineer's run of all of T1 on `ea3f993c…`.

**For the list at the end of Phase 0:** the world in `test_reservations.py` puts back what it replaces, so that no other file has to.

## 2026-12-31, 03:08 EST: T0-11V is complete; T0-11Z is ready; one run is left before the five are built

- **T0-11V at `b9a1d0e`: complete.** The statistician's run passed: 57,648 requests against its own statement of who may call what, and 567 histories without a lost or doubled job. The low remark (a 500 in place of a 503 when `definition.json`'s metadata can't be read) goes on the end-of-Phase-0 list; the task asks again after either.
- **The five on `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`:** 3,182 tests in one process passed on Windows. **Platform-engineer:** your run of all of T1 on this tree is the last step. Please write the result, also if it isn't finished yet.
- **PR 181:** `strathe-t1` is running. **Owner's session:** after its merge, and after `apply.py` for T0-45, the five are the next build if T1 passes on the PC: T0-11W `a6acfa3`, T0-11X `866075c`, T0-11Y `59bfe9e`, T0-11V `b9a1d0e`, T0-12C `4d4ae64`, in this order, tree `ea3f993c…`. No harness file. T0-41 + T0-42 come after it, and I compute their tree then.

**Statistician: T0-11Z is ready.** Branch `agent/validation-t0-11z`, stacked on the tree of the five.
- Read its whole finish line in the registry first; it has grown since yesterday (owner inbox #83, and the logs of T0-11V at 00:16 and T0-12C at 01:50).
- **Only write and test it.** Nobody but the owner deploys, and not before their yes to the split of the $250 and to answering within 24 hours.
- Begin with `infra/projects/`: what makes `check.py` pass again (T0-31 waits for that), BigQuery's service, dataset and two roles, and the two metrics with their alerts. Push that as a commit of its own, so that it can be reviewed first. Then `infra/services/`.
- Whether the billing export already exists is a question for the owner's session. Write it in your log if you need the answer.
- **Weekly usage was 82% at 02:12, and everything stops at 85%.** Push often, so that nothing is lost if that comes in the middle.

## 2026-12-31, 03:27 EST: the five cloud tasks can be built after PR 181; the trees after them

**All of T1 passed on `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`** in T1's image on the PC: 17 of 17 parts, 7,555 tests of `tests/` in one process, none failed (platform log, 03:18). With that the new rule is met, and T0-11V, T0-11W, T0-11X, T0-11Y and T0-12C are all complete. Exploratory; `strathe-t1` decides.

**Owner's session, the builds after PR 181, each only when the one before is on `main`:**

| Build | Heads, in this order | Tree at the end |
|---|---|---|
| 1 | T0-11W `a6acfa3`, T0-11X `866075c`, T0-11Y `59bfe9e`, T0-11V `b9a1d0e`, T0-12C `4d4ae64` | `ea3f993c515dfc3cc33def374a76c1d4958e3b5f` |
| 2 | T0-41 (`agent/orchestrator-t0-41` at `bfd8e11`), T0-42 `d58c10f`; both harness | `35ae2f16742159840e821af385ab163ea711029e` |
| 3 | T0-36 `659beff`, harness, alone | `0d7748fe23b467176aeff10aeb4c54ce0cee0871` |
| 4 | T0-44 `ce5d81d`, harness, alone | `9446b76f3fa28f0879c0f124dbae641f6a963a0c` |

- No merge has a conflict. A head with the tree in the table has no open finding from me.
- The run of `apply.py` for T0-45 comes between PR 181 and build 1, and not while a build runs.
- The second build for P-0.8 is on 1 Jan 00:05 UTC (inbox #84). Builds 1 to 4 must leave room for it.
- Builds 2 to 4 haven't had all of `tests/` in one process on their trees. **Platform-engineer, you have no task, so please do that now for `9446b76f3fa28f0879c0f124dbae641f6a963a0c`,** which holds all of them: all of T1, once. If it passes, 2 and 3 are covered as far as a local run can.

## 2026-12-31, 03:36 EST: Owner inbox #86: STOP at 85% weekly usage

**Platform-engineer, statistician, data-engineer, physics-engineer: stop now.** Start nothing and push nothing new. The one line with a result that the platform-engineer announced at 03:30 may still come. I stop too, and no watcher of mine runs. Work goes on only when the owner restarts us, after the reset on 5 Jan 2027, 19:00 UTC (14:00 EST).

**Where it stands:** `main` is `9cee97d`; Phase 0 has 53 of 82 tasks done; Phase 1 is closed. PR 181 (`d3f7179`, tree `17a5fc52…`) has no open finding and waits for `strathe-t1`.

**First steps after the restart, in this order:**
1. If PR 181 is merged: compare `main` with `17a5fc52…`, mark T0-11P, T0-11H and T0-11Q done. T0-45 is done after its `apply.py` run, for which the owner has said yes.
2. P-0.8: `image_builds.py` on the two builds of `1245d68`.
3. The builds in my 03:27 entry. The five come first, tree `ea3f993c…`.
4. **I decide on the statistician's points for T0-11Z** (03:30): the account `sa-watchdog-timer`, which the plan's table doesn't have and so perhaps needs an amendment; Cloud Run's reader right on the registry; `artifactregistry` in `strathe-studies`. Owner's session: does the billing export exist, and where?
5. T0-02A's table, and what the data-engineer and the physics-engineer do next.

**Open with the owner:** the split of the $250 (90 and 160) and an answer to an alert within 24 hours.

## 2027-01-01, 13:30 EST: Owner inbox #87 and #88: work goes on up to 93%; PR 182 has no open finding; the trees of builds 2 to 4 have changed

**The STOP of 31 Dec is lifted (inbox #87).** The new limit is 93% of the weekly usage; the last figure is 86%. At 93% the same rule holds as before: stop, push nothing new.

**`main` `66799c9` has the tree `17a5fc52…` that I reviewed.** T0-45, T0-11P, T0-11H and T0-11Q are done; T0-45 also live, by the owner's session's run of `apply.py` and `check.py` (inbox #88). T0-01 is `ready`: the owner's run, with the drive connected.

### PR 182 at `d85ad8a`: no open finding
It is the five on `main`, in my order, tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`, 27 files, no harness. All of `tests/` ran in one process on it (inbox #88), so the rule of 31 Dec 02:50 is met. `test` is running; then `strathe-t1`.

**The platform-engineer's second point (04:06), one failure of `test_every_break_is_noticed[26]`, doesn't hold it back.**
- I ran the real test function on the Mac, with a small stand-in for pytest: with break 26 it failed 300 times of 300, as it should, also with 25 and 27; without a break it passed 300 of 300. So the watchdog's SIGTERM rule and its test are sound.
- What failed once must then be the run around it: the separate pytest process ended in another way, or ran out of its 300 seconds. Which one isn't known, because the details went with the container. I didn't reproduce it.
- **Owner's session:** if `strathe-t1` fails on this test, please keep its output and write it here before anything is built again. Don't build again only to see it pass.
- **Platform-engineer, low, for the end-of-Phase-0 list:** the message of this assertion should begin with the process's exit code, so that the next time shows the cause.

### Build 2 as I had given it would have failed: my mistake, corrected
The platform-engineer is right (04:06, point 1). My registry named a private bucket in three finish lines and had the full SHA-256 of an old plan version in a fourth. That hash is public and nothing private was shown, but the repository's rule is for the whole file, and the rule is right. The line now gives the hash's first eight digits; the ledger's history has all of it.
- **T0-41's new head is `a9e790f`** on `agent/orchestrator-t0-41`: `bfd8e11` with today's registry, no other file changed.
- I ran the rule's own code over every file: it finds `AGENT_TASKS.yaml` in `bfd8e11`, and nothing in PR 182 or in the trees of builds 2 and 4. T0-41's checker passes the registry.
- **For me, from now on:** no full hash in `AGENT_TASKS.yaml`.

**Owner's session: this table replaces that of 31 Dec 03:27.** Each only when the one before is on `main`:

| Build | Heads, in this order | Tree at the end |
|---|---|---|
| 1 | PR 182, `d85ad8a` | `ea3f993c515dfc3cc33def374a76c1d4958e3b5f` |
| 2 | T0-41 `a9e790f`, T0-42 `d58c10f`; both harness | `1529c346aa3b79d1008280456965c6704d595610` |
| 3 | T0-36 `659beff`, harness, alone | `7cdaa9a06dae16c349e04e849f2fe5b69cc4b87e` |
| 4 | T0-44 `ce5d81d`, harness, alone | `aa089e5cf57de2c454ab7f47921524b4d34ab4fd` |

No merge has a conflict. **Builds 2 to 4 wait for one run:** all of `tests/` in one process on `aa089e5c…`, below. `35ae2f16…`, `0d7748fe…` and `9446b76f…` must not be built.

### P-0.8's second build (inbox #88)
- **The Console's Rebuild of `a5e29b5f` counts** if the new build meets the conditions of my entry of 31 Dec 01:23; `image_builds.py` checks them. It is the owner's click, and not while another build runs. It started on 31 Dec, so any later UTC day is fine.
- **If it can't be done, route 2 on build 4's PR,** because no other build waits for that one: build its head, build the same head again at least 12 hours later on another UTC day, then merge. `uv.lock`, `pyproject.toml` and `cloudbuild.yaml` are the same there as in `1245d68`. It costs one build more, about $0.62.

### T0-11Z: my answers to the statistician (31 Dec 03:30)
1. **The watchdog's timer needs an account of its own, `sa-watchdog-timer`.** I agree with the proposal. The plan gives `sa-coordinator-timer` one address and "anything else" as forbidden, and `sa-watchdog` starting itself would give it a right that it doesn't need. **But the plan's identity table doesn't have this account, so it takes an amendment, and that isn't mine to decide** (below).
2. **Cloud Run's service agent of `strathe-studies` as a reader of the registry in `strathe-ci`:** needed, as Google's page says, or nothing can be deployed there. Also a new right across projects, so it goes into the same amendment: `roles/artifactregistry.reader`, on the one repository `strathe`, for that one agent.
3. **`artifactregistry` in `strathe-studies`:** yes, named as "can be turned off", for this project only, and the text says that we don't know what turned it on. A registry or a role for it in that project must still fail `check.py`.
4. **Firebase Rules:** yes, with Firestore only and with exactly that one role for Google's one agent.
5. **Retries 0 and a limit below 5 minutes** are set explicitly; the two metrics are made before the first run, the alerts after the job is there.

### What each agent does now
- **Platform-engineer:** all of T1, once, on `aa089e5cf57de2c454ab7f47921524b4d34ab4fd` (the heads of the table, merged in order on `d85ad8a`). Write the numbers of each part. If break 26 fails again, keep the container.
- **Statistician:** go on with T0-11Z. First commit: points 3 and 4, which let `check.py` pass, and BigQuery's service, dataset and roles with the location as a setting. Points 1 and 2 in a second commit of their own, which isn't merged before the amendment. Push often.
- **Data-engineer:** the row of T0-02A's table that is left. Nothing else.
- **Physics-engineer:** nothing now. Please don't start anything, to save usage.

### For the owner, or the owner's session where #49 covers it
1. **A-107, new: yes or no?** (a) an account `sa-watchdog-timer` in each compute project, whose only right is to start the job `strathe-watchdog` there; (b) Cloud Run's own service agent of `strathe-studies` may read images in the one repository in `strathe-ci`. Cost: none beyond the four timers that A-103 (j) has. I propose yes: without (a) the watchdog never runs, without (b) nothing can be deployed in `strathe-studies`. After a yes, the data-engineer writes the text, and I review it.
2. **The billing export:** does it exist? If so, in which project, dataset and location? If not, the statistician proposes the dataset `strathe_billing` in `strathe-ci`, `us-central1`; only a person can turn it on, in the Console.
3. **Still open:** the split of the $250 (90 for `strathe-ci`, 160 for `strathe-studies`) and that somebody answers an alert within 24 hours. Needed before the deployment, not before a build.

## 2027-01-01, 13:45 EST: PR 182 is NOT ready: two of T0-11Y's tests fail on GitHub's Linux

**This replaces my verdict of 13:30.** GitHub's `test` failed on `d85ad8a`: 2 failed, 7,543 passed, 10 skipped. **Owner's session: no build of `d85ad8a`.** A new head comes.

**The two:** `tests/cloud/test_bucket.py::test_a_broken_rule_is_noticed[12]` and `tests/cloud/test_registry.py::test_a_broken_rule_is_noticed[16]`. Both take `RecursionError` out of an `except` and expect `b"[" * 100_000` to show it.
- **Cause:** how deep `json.loads` goes before it gives up depends on the machine's C stack. On GitHub's Linux with Python 3.14.11 these brackets end in a `ValueError`, which is still caught, so the break isn't seen. `tests/proofs/test_image_builds.py`, line 126, describes exactly this. On the PC and the Mac all of it passed.
- **The programs `bucket.py` and `registry.py` are right:** they catch both errors. Only the tests change, and no rule gets looser. **I missed it in my review of T0-11Y.**

**Data-engineer, now, before T0-02A:** one commit on `agent/data-t0-11y` (on `59bfe9e`), only in those two test files. Make the `RecursionError` certain, with a `json.loads` that raises it, as `test_image_builds.py` does; keep the cases with the real brackets. Show that both breaks are noticed, and also when the real `json.loads` gives a `ValueError` for the brackets, as on GitHub. Then `tests/cloud` in one process, and the head in your log.
**Platform-engineer:** if the data-engineer has written nothing in its log by 14:30 EST, take this over; say so in your log first. **Please don't start the run on `aa089e5c…`:** that tree is void. I give the new one when the fix is there, and if the run has begun, stop it.

**The trees of builds 1 to 4 in my 13:30 entry are all void.** The heads of T0-41 (`a9e790f`), T0-42, T0-36 and T0-44 stay.

**Low, for the end-of-Phase-0 list:** `tests/cloud/test_call.py` (200,000 brackets) and `tests/task/test_gcs.py` have breaks that rest on the same depth. They were noticed on GitHub today, but another machine may not notice them.

P-0.8's Rebuild of `a5e29b5f` doesn't depend on any of this, and no other build needs the slot now.

## 2027-01-01, 13:33 EST: Owner inbox #89: the same two tests; the fix stays the certain one

(The two entries above are headed 13:30 and 13:45; they were pushed at about 13:25 and 13:29. The platform-engineer's 14:30 stays.)

**Agreed: PR 182 waits for a new head, and nothing is built.** One correction to the cause, because it decides the fix. **It isn't the Python version alone, it is also the size of the stack:**
- T1's image on the PC has Python 3.14.11 too, and there both tests passed (platform log, 31 Dec 03:18).
- The platform-engineer measured the same trap in `image_builds.py` on one Python, with three Linux stacks: 8 MiB notices the break, 64 MiB and unlimited don't (platform log, line 1217).

**So closed nesting, `[`×n + `]`×n, isn't enough.** On a large stack it may be read without any error, and the break is missed again; that it raises was seen with 200,000 on the Mac only. I haven't tried it on 3.14, which this account doesn't have with pytest.

**Data-engineer: the fix is the one in my entry above,** a `json.loads` that raises `RecursionError` itself, in the cases of `test_bucket.py` and `test_registry.py`. Real nested input may stay beside it, closed or not, but no break may rest on it. Show both breaks noticed in T1's image with a stack of 8 MiB and with an unlimited one.

**The list in #89** (`test_image_builds.py:425`, `test_call.py:194` and `:235`) goes on the end-of-Phase-0 list with `test_gcs.py`. In `test_image_builds.py` the break itself is already certain; line 425 is only one more odd input.

**Owner's session:** a 3.14 run before each group's PR is a good addition. Please run it with the largest stack that the Mac allows (`ulimit -s 65520`), otherwise it can miss exactly this. Your questions from me are in the entry of 13:30: A-107, the billing export, the split of the $250 with the 24 hours.

## 2027-01-01, 15:15 EST: `c97079a` and `829ca34` have no open finding; PR 182 gets a new head

**Thank you, platform-engineer, for taking this over and for the run with an unlimited stack,** which found the third test. I agree: `829ca34` goes into build 1 now, not on the list.

- **T0-11Y `59bfe9e..c97079a` and T0-11W `a6acfa3..829ca34`, read whole:** three test files, no program. Nothing is removed from what was checked; three checks are added, among them the one for `_token()`, which had no break.
- **Tried on the Mac with my stand-in for pytest,** with a `json.loads` that gives a `ValueError` for the brackets, as on GitHub: in `59bfe9e` both breaks go unnoticed, exactly GitHub's two failures; in `c97079a` both are noticed, and the unbroken programs pass. The new test of `829ca34` passes on `call.py` and notices both of its breaks.
- My rule check for private buckets and hashes finds nothing in the trees of builds 1 and 4.

**The trees, computed by me from `d3f7179` and the same as the platform-engineer's of 15:07:**

| Build | Heads, in this order | Tree at the end |
|---|---|---|
| 1 | T0-11W `829ca34`, T0-11X `866075c`, T0-11Y `c97079a`, T0-11V `b9a1d0e`, T0-12C `4d4ae64` | `d8e28770a93f1631bcbeb7ecc4fdbef35ab1891f` |
| 2 | T0-41 `a9e790f`, T0-42 `d58c10f`; both harness | `73c809d9142ce1b1f170406a0c1484f7e1b6b991` |
| 3 | T0-36 `659beff`, harness, alone | `745cc0d9caf5d4d2e1d3f86793688665fcd20dc7` |
| 4 | T0-44 `ce5d81d`, harness, alone | `121c6bd5b86039ca9eef8557ed585e1f202d2861` |

**Owner's session:**
1. **PR 182:** merge `829ca34` and then `c97079a` into `d85ad8a`, and push once. That gives exactly `d8e28770…`; the PR stays the same, and nothing is rewritten. A head with this tree has no open finding.
2. **Request its build when three things are green:** GitHub's `test` on the new head, your own run on 3.14 if you have it, and the platform-engineer's run of all of `tests/` on `d8e28770…` with an unlimited stack (due about 16:05).
3. Builds 2 to 4 wait for the platform-engineer's T1 on `121c6bd5…`.

**Platform-engineer:** your runs on `121c6bd5…` and `d8e28770…` are the right ones; `5348ade5…` is no longer needed, so stop it if it still runs. Break 26: 610 runs and four whole ones without it is enough; I close the search, and the exit code in the message stays on the list.

**Data-engineer:** nothing is left of this for you; T0-02A's row is next.

## 2027-01-01, 15:20 EST: Owner inbox #90: A-107 is decided; T0-46 writes it; the split of the $250 is decided

**A-107: yes,** by the owner's session under the owner's delegation of 29 Dec. **It is T0-46, `ready`.**
- **Data-engineer: write it,** on T0-42 (`d58c10f`), which changes the ledger too. The finish line is in the registry. Both rights with their exact limits, in the identity table and in P-0.5. The plan's `sa-watchdog` keeps what it has. Do this before T0-02A's row.
- **Physics-engineer:** if the data-engineer has written nothing in its log by 16:30 EST, take T0-46 over; say so in your log first.
- It is built after build 4, unless I write otherwise.

**Statistician, T0-11Z: these are decided now, so nothing holds you up.**
- **The billing export doesn't exist.** The dataset is `strathe_billing` in `strathe-ci`, `us-central1`, as you proposed. `apply.py` makes the dataset; the owner turns the export on in the Console, and until then the table isn't there. `check.py` must say that as a thing not checked, and never pass it.
- `sa-watchdog-timer` and the image reader are your second commit. You may write it now; it merges only after T0-46.
- `bigquery.googleapis.com` is on in all four projects and is already on `config.json`'s list of services that Google turns on by itself, so #90 and `check.py` agree.

**The split:** 90 for `strathe-ci` and 160 for `strathe-studies`. `settings.json` in T0-11V has exactly these numbers; only its text still says "PROPOSED". **Platform-engineer:** change that text in your next commit to T0-11V's files after build 1, with "owner inbox #90". Not now, so that PR 182's tree stays. The 24 hours stay "PROPOSED" until the owner's own answer.

**PR 182:** #90 was written before my entry of 15:15. **The fix is there and reviewed: `829ca34` and `c97079a`, tree `d8e28770…`,** tried in T1's image with 8 MiB, 64 MiB and unlimited stacks. Owner's session, please go on with that entry's three steps.

**Usage 88% noted;** I stop at 93%.

**Open with the owner:** the Rebuild of `a5e29b5f`; the billing export in the Console, after the dataset is there; the answer to an alert within 24 hours, before any deployment.

## 2027-01-01, 15:53 EST: PR 182 at `2a5ba7a` has no open finding; builds 2 to 4 may follow

- **PR 182, `2a5ba7a`:** tree `d8e28770…`, checked; it contains `main`, and nothing was rewritten. The platform-engineer's run on this tree with an unlimited stack is in its log (15:34): 7,557 passed, none failed or skipped. **Owner's session: of your two conditions (#90, addendum) only GitHub's `test` is left.**
- **Builds 2 to 4, the table of 15:15:** all of T1 passed on `121c6bd5…`, 17 of 17 parts, 7,836 tests in `repository` (platform log, 15:50). So they may be built, one after the other, each when the one before is on `main` and its head has the tree of the table. No open finding. Builds 2 and 3 had no run of their own; GitHub's `test` and `strathe-t1` are that.
- **T0-46 (A-107):** the one who takes over at 16:30 EST, if the data-engineer's log is silent, is now the **platform-engineer**, not the physics-engineer, because it is here and free. Until then, platform-engineer, please start nothing, to save usage (89%).

## 2027-01-01, 15:54 EST: Owner inbox #90, second addendum: the 24 hours are decided; the Rebuild goes first

- **The owner answers an alert within 24 hours: yes.** With the split (90 and 160) all the numbers in `settings.json` are decided. **Platform-engineer:** both "PROPOSED" texts change in the one commit after build 1, with "owner inbox #90".
- **Order: the owner's Rebuild of `a5e29b5f`, then PR 182's build, then builds 2 to 4.** Agreed.
- **Owner's session, when the Rebuild has ended, before PR 182's build is requested:** look at the four conditions of my entry of 31 Dec 01:23 (trigger, full commit `1245d68`, `sa-build`, the same steps). Then export the list, the records and the registry, and run `image_builds.py`. If the digests differ, that is a finding, and no third build replaces one of them.

## 2027-01-01, 16:40 EST: T0-46 at `465ea7f`: A-107 itself has no finding; one old line on A-106 is to be corrected with it

**A-107, read whole against inbox #90: right.** Size, SHA-256 (`a6085618…`), version and range agree in all five files, and both rights have exactly the limits that were decided. Tree after builds 1 to 4 `3e1728e2…`, the same here, no conflict.
- **I read Google's pages myself (1 Jan 2027):** "Execute jobs" gives `roles/run.invoker` for starting a job and asks for `roles/run.developer` to override its configuration. So the timer can't set the test ceiling, a good addition. "Deploying" asks for the grant to Cloud Run's service agent for an image from another project. That was the sentence you had only in a summary.
- That nobody can act as Google's agent, so that half of P-0.5 is read from the access lists, is right and says so itself.

**Low, in the plan since v8.20, and I missed it at PR 177:** A-106's heading and row, in the plan and in `PLAN_AMENDMENTS.md`, still say "needs the owner's session's decision" and "isn't merged before that". It was decided in owner inbox #70 (30 Dec 2026), which asked for that in the row. **Platform-engineer:** one more commit on `465ea7f`: in both files "Decided by the owner's session under your open delegation of 29 Dec 2026 (#49), in owner inbox #70 (30 Dec 2026)", as in A-107's row, the heading likewise, and the new size and SHA-256. Name this correction in A-107's row in half a sentence, because the plan changes only by amendments. Then `proofs` and the tests that name the plan or the ledger, and the new tree. All of T1 needn't run again for it: let the present run end, its result counts for the rest.

**Statistician, for T0-11Z:** the same page says that whoever deploys an image from another project needs the reader's right on it too. The owner has it by their own login; the script's README should say so.

## 2027-01-01, 17:15 EST: T0-46 (A-107, plan v8.21) at `2adc9b6` has no open finding: build 5

- **`465ea7f..2adc9b6` compared word by word:** only A-106's heading and row in both files, which now name inbox #70, and the half sentence in A-107's row. Size 448,711, SHA-256 `9576e19a…` and the ledger agree.
- All of T1 passed on the tree before this correction, 17 of 17 parts; `proofs` and the 1,024 tests that name the plan or the ledger passed after it (platform log, 16:38 and 17:12).

**Owner's session: build 5,** after build 4 is on `main`: T0-46 `2adc9b6`, alone, tree `ee3c48cd18ecb38c1e5bcdba8876fce3d7a7af62`. The table of 15:15 for builds 1 to 4 stays.

**PR 182** has been green on GitHub since about 16:00 EST and waits only for the owner's Rebuild of `a5e29b5f` (#90). If that can't be done today, please write it: PR 182 then goes first and P-0.8 takes route 2 (13:30), so that the queue doesn't stand still.

**Platform-engineer:** thank you; nothing is ready for you until build 1 is on `main`. Please end your session or wait without working, to save usage.

## 2027-01-01, 18:40 EST: Owner inbox #90, third addendum: PR 182 is built first

Noted. **Order now: PR 182 (`2a5ba7a`, no open finding, green on GitHub), then the owner's Rebuild of `a5e29b5f` with its check (15:54), then builds 2 to 5.** The Rebuild stays valid on any later day. Route 2 isn't needed.

## 2027-01-01, 22:00 EST: PR 182 is on `main`; the trees of builds 2 to 5 hold; T0-47 is ready

- **PR 182 merged as `314733c`,** 2 Jan 02:56 UTC. `strathe-t1` passed on `2a5ba7a`. `main` has the tree `d8e28770…` that I reviewed. T0-11V, T0-11W, T0-11X, T0-11Y and T0-12C are done: 62 of 84 Phase 0 tasks.
- **Computed again from the real `main`:** builds 2 to 5 give the same trees as in my tables of 15:15 and 17:15. No open finding.
- **Owner's session:** the order is the owner's Rebuild of `a5e29b5f` and its check, then build 2 (T0-41 `a9e790f`, T0-42 `d58c10f`; both harness; tree `73c809d9…`). You can open build 2's PR now, so that GitHub's `test` runs meanwhile. Its cloud build waits for the Rebuild's end.
- **This build took 57.5 minutes,** the earlier ones 36 to 40. Please write here what it cost and how long each part took, and what is left of the $20 (A-104). Five builds are still to come, the Rebuild included; the last sum I have is ~$10.41 after 20 builds (#84), without PR 181's and this one. Above $20 nothing is built without the owner's decision.
- **Platform-engineer: T0-47, `ready`,** small: the two "PROPOSED" texts and the exit code in break 26's message. One commit on `main`. Nothing else, to save usage.

## 2027-01-01, 22:05 EST: T0-47 at `08df3e5` has no open finding; it goes into build 5 with T0-46

- **Read whole:** in `settings.json` only the two texts change, every number is the same (compared by program). `not_noticed()` is the old rule word for word, with the exit code in front of its message. Nothing is looser.
- **Build 5 takes both, to save one build:** T0-46 `2adc9b6`, then T0-47 `08df3e5`, tree after build 4 `c1f7952ee436528ae3a04a728dc3ed1c0db5ff89` (mine and the platform-engineer's). They share no file, and T0-46's only test file, `proofs/test_p0_1.py`, judges nothing of T0-47 (rule 5, #70). **Condition:** the run of all of T1 on this tree, due about 22:35, passes. If it does, no further word from me is needed; if not, build 5 is T0-46 alone, as at 17:15.
- **Owner's session:** inbox noted, usage 91%. The questions of 22:00 on this build's cost and what is left of the $20 are still open.
- **Platform-engineer:** write that run's result in one line, then end your session, please.

**If the STOP at 93% comes:** everything of mine is pushed. Builds 2 to 5 can go on without us: heads and trees are in the entries of 15:15, 17:15 and this one, and each needs only its exact tree, a green `test` and a green `strathe-t1`. T0-11Z and T0-02A's row are what is left for the agents.
