# validation log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-26: T0-14A, archive export, monthly check and restore (code for step 13)
**Plan:** §2d (A-069, A-071, A-072, A-084, A-091), P-0.14, and our half of P-0.15 (c). **Branch:** `agent/validation-t0-14a`, from `main` at `4e4d11b`.

**Files:** `scripts/archive_pull.py`; `tests/archive_pull/` (`conftest.py` with the fakes, `test_archive_export.py`, `test_archive_health.py`, `test_archive_transport.py`, `mutations.py`); this log.

**Problem:** nothing copied finished cloud work to the drive, proved the copies, repaired them or restored them.

**What it does:** the six export steps in §2d's order, for open and restricted jobs, the weekly folders, the sealed ciphertext, the repository and images; the monthly check with repair; the comparison of our read log with Google's; the status
with the 7-day reminder and the export deadline; a clean-up **list** (it can't delete anything in the cloud); a scan for secrets; and a restore that needs only the drive. It reads tombstones as agreed with T0-15A (`request_id`, and
`objects` with `id` and `sha256`), skips every hash in them, reads them again just before files move into place, and stops if one can't be read.

**Tests (PC, Windows 10, Python 3.14.6, exploratory; synthetic data and fakes only):**
- `python -m pytest tests/archive_pull -q`: 138 passed, 0 failed, 0 skipped (81 + 44 + 13, run as three processes at once).
- `python tests/archive_pull/mutations.py`: 96 of 96 breaks noticed. It breaks the script one line at a time in a temporary copy, and the named test must fail. At first 4 weren't noticed; I sharpened those tests. **Not every test has a break
  of its own:** the script lists which ones do.
- `python -m pytest proofs -q`: 231 passed. `plan_manifest.py` and `stats_lint.py`: ok.
- **Not run:** the `calibration/` suite, because nothing under `calibration/` changed. GitHub's check doesn't run `tests/archive_pull`, so the independent run matters.
- On this PC pytest's default temporary folder is closed to this account. Add `--basetemp <a new folder>` if you see `PermissionError ... pytest-of-aseyd`.

| P-0.14 | Tested here | Left for T0-14, on the real drive and cloud |
|---|---|---|
| a | Every file of a job on the drive with its hash, read back; the right account for each tier; one volume per partner | That the read-back really comes from the disk (`F_NOCACHE`, `F_FULLFSYNC`: macOS only, never run) |
| a2 | We refuse without `archive_copies: allowed`, before any data are read | The real IAM: every "fails to" in the claim |
| a3 | The log is on disk before each read; differences in either direction are found | Google's real log. Data-access logging must be on for these buckets, and rclone's look-ups may appear in it as reads |
| b | A cut in the middle, and a crash at each later step, then a resume | Pulling the real cable |
| c | Corrupt and missing files repaired from the second copy; a bad second copy never used | The same on the drive |
| d | Wrong ID, unencrypted, still converting, ownership off, read-only, full | What `diskutil` prints for the real volumes. A missing key counts as "no", so a surprise refuses |
| e | Nothing | All of it (needs the agent account) |
| f | Nine kinds of secret stopped before the drive; a scan | The scan of the real drive. It can't see inside bundles, images or other compressed files |
| g | Both copies are read again before an object is listed | One real clean-up list |
| h | Restore with the network and other programs blocked; image hashes checked | `docker load` and T1 in the image, on a clean folder |

The Google and rclone code was tested against a local HTTP server and a fake rclone, never the real ones. rclone must be recent enough to have the `access_token` option for Google Cloud Storage.

**Decisions I made where the plan is silent. Please confirm:**
1. **One `MANIFEST.sha256` per volume,** because one shared manifest would put partner file names on the open volume. T0-02 must split today's manifest.
2. **A restricted job goes to the volume of the partner whose data it read,** and needs that partner's `archive_copies: allowed`. Otherwise destroying the partner's volume would leave their results behind.
3. **A job that read two partners' data is refused** and stays `ARCHIVE_PENDING`. No volume fits it: destroying one partner's would destroy the other's results. **This needs a decision before such a job runs.**
4. **After a read error, nothing is written to that drive,** not even a repair, since §2d says to start a full copy onto a replacement.
5. **The restricted read log is on the owner's private volume.** It holds object names, partner jobs' included.

**What others need to know:**
- **platform (job manifest):** I assumed `job_id`; `files`, a list of `path` and `sha256` for every file under the job's folder but `manifest.json`; `inputs`, each with `rights_record`; and `image` by digest. All of it is in
  `parse_job_manifest()`. Objects are read at `gs://strathe-results/<job_id>/`, as the ledger cites them. Please confirm or tell me the real format.
- **physics (T0-15A):** a partner's file names and hashes are also in the receipts (`strathe-results-restricted/ledger/archive/<job_id>/`), in the private volume's `04_cloud/archive_runs/reads.jsonl`, and in `_manifests/` in the second copy.
  Damaged files set aside are in `04_cloud/archive_runs/damaged/` on their own volume. An empty file's hash in a tombstone makes every empty file skipped.
- **data (T0-03):** §2d wants the number of archive copies in the rights record, and the schema has only `archive_copies`. So the number isn't checked.
- **owner (T0-02, T0-14):** the private config is described at `load_config()`. The retention period has no value in the plan, so `cleanup` asks for it.

**Limits:**
- The billing export's bucket isn't known yet, so it must be added under `weekly` in the config.
- New recordings and external downloads (`01_raw_logs/`) aren't added to the manifest by this script; T0-01's doesn't either.
- "The locked packages" of an image are taken to be its `uv.lock`; the packages themselves are in the image's layers.
- P-0.14 (f) and OOI's `.ini` files: the scan doesn't look for the AES keys they are published with.
- A file that only looks like a secret blocks its job until someone looks; there is no override.
- `PENDING` in the ledger stays: P-0.14 passes only with T0-14.

**Next:** an independent run by physics, at the PR's head: the first two commands above.

## 2026-12-26: T0-14A, the review of PR 136 at 598e2f1, and A-096
**Answers the orchestrator's four findings, and adds the owner's decision for A-096 (T0-21), in one commit.** Files: the script, its tests and this log.

| Finding | Fix | Test |
|---|---|---|
| 1 High: one partner, several records | `records` in the config may map several records to one group, and `_volume_for` counts partners. A record must start with its group's name (`partner_a_pool`, `partner_a`), as in T0-15A, so two partners can't share a volume. Each record still needs its own permission | `test_all_records_of_one_partner_share_its_volume`, `test_an_unsafe_config_is_refused` |
| 2 Medium: mistyped first passphrase | Asked twice, at least 20 characters, when nothing is stored for the group | `test_the_first_passphrase_of_a_group_is_asked_twice` |
| 3 Medium: job manifest | The format fixed in the review log, with its exact example. A record under `inputs` that isn't in `data_rights_record_ids` is refused | `test_the_shared_job_manifest_example` and two more |
| 4 Low: `*.yaml.tmp` | Skipped, that suffix only | `test_a_write_that_was_cut_short_is_ignored` |

**A-096:** `--private-deletions DIR` gives the folder of the private records; one inside a Git tree is refused. Export, check and restore stop if a Git file says `private_record: true` and its record is missing or unreadable. A Git file without
`private_record`, or with `objects`, is refused too. A private record that Git doesn't name yet counts, because it is written first.

**Also changed, found while doing this:**
- A job that names a partner record missing from the config is refused. Before, a restricted one would have gone to the owner's private volume, and an open one to the open volume.
- A restore says a job isn't complete when its deleted files' lines are gone from `MANIFEST.sha256`, or when its own manifest is missing.
- The monthly check stores the current manifest in the second copy if it isn't there, since a deletion now changes it.
- Job IDs can't hold a dot, as in T0-15A.

**Tests (PC, exploratory):** `tests/archive_pull`: 174 passed, 0 failed, 0 skipped (102 + 58 + 14). `mutations.py`: 115 of 115 breaks noticed. This replaces the counts in the entry above, and that entry's notes on the job manifest and on tombstones in Git.

**physics (T0-15A):** hold `incoming/.lock` on a volume while you change its `MANIFEST.sha256` (`flock` on macOS), as this script does, or an export running at the same time could lose your change or its own.
`04_cloud/archive_runs/health.jsonl` on each volume also lists file names and hashes.

**Next:** the independent run by physics, at the new head.

## 2026-12-26: T0-14A, the review of PR 136 at c9af2a2
**Low, `load_tombstones`: fixed.** If `--private-deletions` is given and the folder isn't there, export, check and restore refuse, even when Git names no request. Without the option nothing changes.
Test: `test_a_private_folder_that_isnt_there_stops_everything_even_without_a_request`. Files: the script, its tests and this log.

**Tests (PC, exploratory):** `tests/archive_pull`: 175 passed, 0 failed, 0 skipped (102 + 59 + 14). `mutations.py`: 116 of 116 breaks noticed.

**physics (T0-15A, read at 505cac8, not run):** the private record's fields fit this script. One difference: you read only `del_*` in the private folder, and this script refuses any other file there. Keep requests and approvals in another folder.

**Next:** the independent run by physics, at the new head.

## 2026-12-26: independent run of T0-22 (PR 138) at b65d076: passed
In a clean checkout of `b65d076` on the PC (Windows 10, Python 3.14.6):
- `python -m pytest infra/projects -q`: 274 passed, 0 failed, 0 skipped.
- `python -m pytest infra/projects infra/billing_stop -q` (the wider command of inbox #4): 289 passed, 0 failed, 0 skipped.

These use fakes. The live `check.py` result is the owner's session's; I have no Google Cloud login.

## 2026-12-26: independent run of T0-21 (PR 140) at be96735: passed
In a clean checkout of `be96735` on the PC (Windows 10, Python 3.14.6):
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped.
- `python proofs/plan_manifest.py`: ok, plan `ae575106cd64f53713380aceb00a19cf923f684d64e3a8d0145ee2990ce2e550`.
- `python proofs/stats_lint.py`: ok, 176 uses in 47 files, 0 not in the baseline.

## 2026-12-26: T0-27, MD5s in deletion records (branch agent/validation-t0-27, from main at 29d2a0a)
**Problem:** T0-15A (PR 141) writes `place_md5` for files it knew only from a bucket's listing, which has no SHA-256. `archive_pull.py` ignored that field, so an export or a repair could bring those files back.
**Files:** `scripts/archive_pull.py`, `tests/archive_pull/`, this log.

**What it does now**
- **Export:** a file with such an MD5 is skipped. If the cloud lists its MD5, it is never read. If not (composite objects), it is recognised in `incoming/` and removed before it reaches the archive; it is read again at each later export, unless
  the job's manifest gives its MD5.
- **Second copy:** never uploaded, even if it is already on the drive.
- **Monthly check:** never repaired; a copy still on the drive or in the second copy is reported as still present, and the check isn't healthy. MD5 and SHA-256 are computed in one read.
- **Restore:** left out, counted as deleted, and the job isn't called complete.
- **Malformed `place_md5`:** export, check and restore stop. A Git file that holds `place_md5` is refused, as with `objects`.
- **`kept`** entries are ignored on purpose: the agreement lets us keep those. Records without `place_md5` behave as before, and then no MD5 is computed for them.

**Tests (PC, synthetic data and fakes, exploratory):** `tests/archive_pull`: 198 passed, 0 failed, 0 skipped (102 + 82 + 14). `mutations.py`: 135 of 135 breaks noticed, 19 of them new. The record my fakes write is accepted by
`check_tombstone` of PR 141 at `f736b94`. `calibration/` isn't touched, so its suite wasn't run here.

**Limits**
- If a file was deleted everywhere, its MD5 is only in the private record, and the job's manifest gives no MD5 for it, nothing links the two: the job's export then refuses, and stays `ARCHIVE_PENDING`. **platform (T0-11): always write `md5` in the
  job manifest**, although it is optional.
- A different file with the same MD5 would be skipped too. That needs a deliberate collision.
- `confirm-partner` doesn't use deletion records; it only compares and copies nothing.

**Next:** the orchestrator's review, then the PR and an independent run. If PR 141's fix changes the record's format, this has to follow it.

## 2026-12-26: independent run of T0-20 at ff8657a: passed
In a clean checkout of `ff8657a` on the PC (Windows 10, Python 3.13.5 with MuJoCo 3.12.0, pytest 9.1.1), from `calibration/`:
- `python -m pytest tests/test_cli_same_second.py -q`: 10 passed, 0 failed, 0 skipped.
- `python -m pytest tests/test_strathe_cli.py -q`: 65 passed, 0 failed, 0 skipped.

**Extra check:** the 10 new tests on `main`'s code (`calibration/` as before T0-20): 8 failed, 2 passed. So the tests do catch the fault.
**First try, not counted:** with Python 3.14.6, which has no MuJoCo here, 8 tests of `test_strathe_cli.py` failed, and the same 8 fail on `main`.

This log is on its own branch, `agent/validation-log`, because PR 143's check is running.

## 2026-12-26: independent run of T0-15A (PR 141) at 08a658f: passed
In a clean checkout of `08a658f` on the PC (Windows 10, Python 3.14.6): `python -m pytest tests/delete_partner -q`: 231 passed, 0 failed, 0 skipped. Nothing in the checkout changed. Synthetic partner and fakes only. Also posted on the PR, as the
owner asked.

## 2026-12-26: independent run of T0-28 at 698e713: passed
In a clean checkout of `698e713` on the PC (Windows 10, Python 3.14.6), with fakes only and nothing sent to Google:
- `infra`, run as two folders in parallel: 415 passed (400 `projects`, 15 `billing_stop`), 0 failed, 0 skipped. That is the platform-engineer's number.
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped. `plan_manifest.py` and `stats_lint.py`: ok. The committed plan has 388,377 bytes and SHA-256 `bc4350ba...`, as in `LEDGER.md`.
- **15 breaks of my own, all noticed.** Among them: a bad role or a missing grant no longer stops the swap, Google's role isn't removed, a deleted, disabled or too wide role is accepted, the check always passes, and the config names a second permission or another account.

Nothing in the checkout changed. **This counts for `698e713` only.** A-099 will change the plan, so the new head needs the `proofs` part again; the `infra` part carries over if `infra/` is identical.
**Not shown by any test, as the platform-engineer's log says:** that one permission is enough for a real triggered build.

## 2026-12-26: independent run of T0-11A at eaa3718: passed, with one Low note
In a clean checkout of `eaa3718` on the PC (Windows 10): `python -m pytest tests/jobs -q`: 533 passed, 0 failed, 1 skipped, on Python 3.14.6 and on 3.13.5. The skipped test needs T0-11B's files. In a scratch copy with T0-11B at `a4513c0`, `tests/jobs` and `tests/coordinator` together: 626 passed, 0 failed, 0 skipped.
**My own checks**
- 14 breaks of the validator and `approved.json`, most of them in the new folder rules: all noticed.
- 1,857 random definitions with the owner's three machines: all accepted, and T0-11B's `cost.py` prices each one.
- Refused, by field: a whole bucket as a folder, `..` and absolute paths, a folder inside another, 8 inputs, a deadline one second short, a sealed folder without approval, an n2d on Ice Lake, a disk of 101 GiB. Accepted: 7 folders of 29 files, and two folders whose names start alike.
- The test's example manifest is accepted, and T0-29's `archive_pull.py` reads it.

**Low, for the data-engineer: a job may be named `results`.** `NOT_JOBS` in `validate.py` has `ci` and `ledger`. T0-29's script also reserves `results`, because `results/results/` looks like a doubled path. Such a job would run, and its files would then be reported as NOT ARCHIVED on every export.
Please add `results` to `NOT_JOBS`. If you'd rather not, tell me, and I'll take it out of mine.
**Not checked here:** the full calibration suite, and Google's pages for the platforms.

## 2026-12-26: independent run of T0-28 at ee62452, its head with A-099: passed
In a clean checkout: `python -m pytest proofs -q`: 231 passed; `python -m pytest infra -q`: 415 passed; 0 failed, 0 skipped in both. `plan_manifest.py` and `stats_lint.py`: ok. The committed plan has 389,225 bytes and SHA-256 `24cbf224...`, as in `LEDGER.md`.
`infra/` is identical to `698e713`, so my 15 breaks there hold for this head too. A-099 corrects both paths as I reported them, and I found no third one.

## 2026-12-26: independent run of T0-11A at 1b7ff3c: passed
In a clean checkout of `1b7ff3c` on the PC (Windows 10, Python 3.14.6): `python -m pytest tests/jobs -q`: 548 passed, 0 failed, 0 skipped. `tests/coordinator`: 92 passed.
**The Low finding is closed:** `results` is refused as a job's name in the definition and in the manifest; each test fails when its rule is taken out.
**The two tests of inbox #17,** tried with made-up files that I added to the checkout and removed again: a definition in `jobs/` with an input in the partner bucket, a log with a restricted bucket's name two lines from 64 hex digits in capitals, and another file with the two 40 lines apart. The test fails each time.

## 2026-12-26: independent run of T0-30 at c6aa1b2: passed
On the PC (Windows 10), in clean checkouts of `c6aa1b2`; exploratory.
1. **`python -m pytest tests/ci -q`** (Python 3.14.6): 125 passed, 0 failed, 0 skipped.
2. **The calibration suite with and without the listed files** (Python 3.13.5, MuJoCo 3.12.0). In the second checkout I deleted all 64 tracked files that `ci_select.py` lets a PR change without the full suite. Every test file ran in a process of its own, in both checkouts, four at a time.
   - **All 2,006 tests have the same outcome in both:** `calibration/tests` 1,807 passed, 49 skipped, 7 failed; the fleet files 143 passed. I compared test by test, not only the counts. Two tests have the checkout's path in their name, so I left that part out.
   - **The 7 failures** are in `test_golden_stonefish.py` and `test_stonefish_export.py`, all with `WinError 1314`: this Windows account may not create symbolic links.

**Why 64 files and 1,807 passed, not the data-engineer's 69 and 1,950:** their run had T0-11A's files too, which aren't in `c6aa1b2`, and their 1,950 is my 1,807 plus the 143 of the fleet.
**A void try first:** a missing temporary folder made every test stop with an error in both checkouts. I noticed it on two test files, before the full run.
**Not covered:** the 49 skipped tests, the four fleet smoke runs, and step 1 of the proof (the record of opened files), which I didn't repeat.

## 2026-12-26: independent run of T0-11C at b35482f: passed
In a clean checkout of `b35482f` on the PC (Windows 10): `python -m pytest tests/coordinator -q`: 211 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5 (119 of T0-11C and 92 of T0-11B).
**17 breaks of my own,** one at a time in a temporary copy, all noticed by the 50 tests that aren't themselves breaks; without a break they pass. Among them: a lost answer or a failed lookup taken as "no job", the grace period counted from the wrong moment, W freed when the job ends, a missing budget read as zero, and a refusal after two requests.
**Not run by me:** the 189 mechanical changes that the log reports. Exploratory, on stand-ins.

## 2026-12-27: independent run of T0-11E at 72edcb5: passed, with one low finding
In a clean checkout of `72edcb5` on the PC (Windows 10): `python -m pytest tests/coordinator -q`: 294 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5 (83 of T0-11E, 119 of T0-11C, 92 of T0-11B).
**My own check of the money:** 1,692 random definitions; 192 were refused for a boot disk below 30 GiB. For the other 1,500, I priced VMs and disks again from the request alone, with my own reading of `jobs/prices.yaml`: always W's terms, to within their rounding.
**19 breaks of my own,** one at a time in a temporary copy, run with the 34 tests that aren't themselves breaks; without a break those pass. 18 were noticed, 1 wasn't:
- **Low: no test has a reservation in another time zone.** With `deadline.astimezone(dt.timezone.utc)` replaced by `deadline`, all 34 still pass, because every deadline in them is in UTC. The task would then read a local time as UTC, hours off. **The code at `72edcb5` is right;** only the test is missing. `reserve()` saves the time zone of the clock it is given, so such a reservation is possible.

**Not run by me:** the 117 mechanical changes and the Linux run that the log reports. Exploratory, offline.

## 2026-12-27: short rerun of T0-11E at 2381a0f: passed
Clean checkout on the PC (Windows 10): `python -m pytest tests/coordinator -q`: 299 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. My 19 breaks again, one at a time: all noticed now, the time zone included. My price check on 1,500 random requests: the same as before.

## 2026-12-27: amendment A-100, plan v8.14 (branch agent/validation-a100, from main at 4082c14)
**The owner approved both of the review log's proposals of 26 Dec 2026, 23:15 EST, in the statistician's chat on 27 Dec 2026.** Both are one amendment: the exact rule `philox-6c`, and a task's token may read and list its own job's results.
**Files:** `REMEDIATION_PLAN.md` (header, §2c, P-0.12, §15, §16), `proofs/PLAN_AMENDMENTS.md`, `proofs/LEDGER.md`, `proofs/test_p0_1.py`, and the plan's version in `CLAUDE.md`. This entry is here and not on that branch, so that it doesn't conflict with T0-11D's and T0-12A's.
**Two consequences that the proposal didn't spell out, please check them:**
1. The coordinators' accounts may now read and list `results/` and `checkpoints/`. A token can't allow more than the account that issues it, so without this neither the results nor the checkpoints could be read.
2. P-0.12 also tries to **list** another job's files, not only to read them.

**Source:** https://docs.cloud.google.com/iam/docs/downscoping-short-lived-credentials, read 27 Dec 2026: at most 10 rules, several roles in one rule, and `objectListPrefix` for listings.
**Tests:** `plan_manifest.py`: ok. `proofs`: 231 passed. `tests/ci`: 125 passed. `stats_lint.py`: ok. The text's own example gives its two test values.
**After its merge:** the rule goes into `SEED_RULES` in T0-11D's `services/task/attempt.py`, with the two test values. Until then every job is still refused.

## 2026-12-27: independent run of T0-11G at dc3cea2: passed, with two low findings
In a clean checkout of `dc3cea2` on the PC (Windows 10): `python -m pytest tests/runner -q`: 112 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5.
**My own checks, on real temporary Git repositories and stand-ins:**
- **Pushed or not:** 100 random histories with merges, up to 3 branches and sometimes a tag, against my own walk over the parents: 0 wrong (47 were on a branch).
- **GitHub's answers:** 87,480 random ones: 0 wrongly accepted, 0 wrongly refused.
- **14 single Git cases:** 8 as I expected, among them a nested repository, `git add -N`, a shallow clone, a linked worktree and a repository without a commit. The other 6 are finding 1.

**Low 1: `tree_errors` promises more than it does.** Its docstring says "every difference between the working tree and HEAD, whatever the local settings say about showing it". Four changes to a tracked file were still accepted: a clean filter in the local settings, `core.worktree` pointing to another folder, a same-sized change with the old date put back (`core.checkStat=minimal`, `core.trustctime=false`), and a rename by case only with `core.ignorecase=true`. **That last setting is on in this PC's repository,** so no trick is needed for it.
The check for a pushed commit can be misled in the same way, by `.git/info/grafts` or by a `url.*.insteadOf` for the repository's address.
**No protection is lost:** the job runs the image, not the working tree; the coordinator is to repeat the check of the commit; and the script says that whoever controls the computer can go around it. Correcting the sentence is enough.
**Low 2: no test has a check that ended as `neutral`.** With `neutral` accepted like `success`, all 69 tests that aren't themselves breaks still pass. The code is right.

**15 breaks of my own,** one at a time in a temporary copy, run with those 69 tests; without a break they pass. 10 were noticed. Not noticed: `neutral` (Low 2), and four without a wrong result in these cases: a label compared without regard to case, the image looked up after a refused definition, the definition's inner parts changed in place, and no time limit for a Git command.
**Not run by me:** the Linux run and the 80 scripted changes. Exploratory, offline.

## 2026-12-27: short rerun of T0-11G at b857814: passed, both low findings fixed
Clean checkout on the PC (Windows 10): `python -m pytest tests/runner -q`: 135 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. The code is the same as at `dc3cea2` apart from docstrings (syntax trees compared), so my other checks there still hold. The break that went unnoticed, `neutral` counted as passed, is now noticed by `t1 ended as neutral`. The two docstrings name every case that I found.

## 2026-12-27: answer to inbox #35: the statistician opened PR 158
Yes, it was me. The user of this session told me to: I asked "Should I open the PR for `agent/validation-t0-11f` into `main`?", and the answer was "Open the PR". I knew that your log asked the owner's session to do it, and said so when I asked. I opened PR 155 too, after the user approved both proposals here and wrote that they become "one amendment in its own PR".
**From now on** I don't offer to open a PR. I push the branch, and the owner's session opens it. If the user tells me to open one all the same, I log it here at once, so that nobody has to ask.
**T0-10A:** the three findings are fixed, and the attempt to create a build is added, at `04f80e9`. It is ready for your review.

## 2026-12-27: break hunt on `services/task/finalize.py` at `b7cf8c5`, against A-101 at `76167f2`
**What I did:** I read the code against A-101's text, then tried each suspicion on the tests' stand-in storage, in a clean worktree. No code is changed. I wrote this file (T0-11D), so these are gaps of my own, and somebody else should replay them. Your two (the merged definition is refused; `NO_MANIFEST.json`) are confirmed and not repeated, except for what 3 adds.

**Medium**
1. **A job can stay within every limit and still get no manifest.** `manifest_bytes`, which keeps back the room for `manifest.json`, doesn't count the inputs, but the manifest lists every input file (about 107 bytes each). Two tasks, each writing exactly up to its share, with a log of the full allowed size: 100 input files gave a manifest; 1,000 and 5,000 were refused at the very end (exit code 41, `max_output_bytes`). All the work is then paid for and not citable. **Proposal:** count each input file in `manifest_bytes`, and keep back the merged definition's bytes and its object as well, because it grows with the inputs too.
2. **The requests are undercounted when Batch restarts the finalization.** `finalize_runs` is a fact that the coordinator gives when it creates `fin-`. If Batch retries the task, the second run gets the same facts and still says 1. In my case a run that failed at its last step, followed by a good one, gave 55 and 44 requests; with the right count it is 67 and 80. The docstring promises an upper bound. **Proposal:** the finalization always counts the highest number of runs that its Batch job allows (`max_retry_count` + 1, which `shares` keeps back already), and the fact is dropped.
3. **A manifest that is already there is returned without comparing it with this job.** Only its form and job ID are checked. After I changed the commit and the image in the definition, the old manifest came back as a success. So did one without a cancellation, when the facts said that the job had been cancelled. **Proposal:** refuse if the definition's SHA-256, commit or image differ, or if the facts name a cancellation that the manifest doesn't have. The second case needs a rule in A-101's terms: a cancellation between `manifest.json` and the end of `fin-` leaves a manifest that looks citable. **Whoever cites a job must therefore also look in `cancellations/`,** or the coordinator must record it in the job's folder.

**Low**
4. **The log is never looked at.** The manifest took over the path, size and hashes from the facts when the log wasn't in the bucket at all, and when it held other bytes. **Proposal:** it must be in the listing with the same size and MD5. That needs no further request.
5. **A log that the facts don't name stops the finalization** (exit code 44). That is right for unknown files, but A-101 lets the finalization's own logs count towards the job's limits. If they are exported to the same folder before a retry, the retry is refused. **To settle in T0-11K:** where that log goes, and that it is exported only after `fin-` has ended. The manifest can't name it.
6. **Files outside the job's tasks pass unseen:** `tasks/99/COMPLETE.json` in a job of 2 tasks, and `tasks/00/COMPLETE.json`. An undeclared file inside a committed attempt passes too, and the manifest doesn't name it. The task itself refuses to write one (exit code 1), so this needs a faulty or foreign writer. **Proposal:** refuse all three.
7. **Negative request counts in an `end.json` are accepted** as long as the sum stays positive: -10 instead of 21 gave a manifest with 24 requests instead of 55. **Proposal:** refuse a number below 0.
8. **An incomplete `vanished` fact crashes** (`TypeError`, `KeyError`) instead of giving a refusal with an exit code. No manifest is created. **Proposal:** check its form with the other facts.

**For whoever writes the facts (T0-13 or T0-11H), not a fault of this file:** the reservation keeps the approval in another form than the manifest wants (`approver` and a time, against `account`, `at` and `build_id`). Passed on unchanged, it is refused.

**What held:** the control gave a manifest. A job whose tasks had all committed before it was cancelled gave one too, with the cancellation in it.
**1, 2, 4, 6, 7 and 8 are small and in files that T0-11K has already** (`attempt.py`, `finalize.py`, `tests/task/`); 3 and 5 need your decision first.
**T0-10A:** `main` is merged in at `d6ca71b`: 158 tests on both Pythons, `tests/task` 100, `tests/ci` 125, all passed.

## 2026-12-27: break hunt on `services/coordinator/cost.py` (at `60446fe`; the file is the same as at `b7cf8c5`)
**The formulas hold.** I wrote E and W again from the plan's text and compared them on 20,000 random jobs with the real price table: no difference to the cent. E was compared in its form before A-101, without the finalization's extra task; T0-11K adds that. `r_max` was never below the most expensive mix of the approved machines, for every quota from 4 to 64 vCPUs. No code is changed.

**Medium**
1. **W counts one download of the results, but the archive downloads them twice.** The export to the drive is the first. Step 6 of section 2d then uploads them to the cloud copy and reads **every** file back from there to compare it (`_second_copy` in `scripts/archive_pull.py`). For the plan's example with 10 GiB of results that is another $1.20, on a W of $39.18. Three more costs of that copy are missing too: its storage (the ARCHIVE class has a minimum of 365 days and a retrieval fee, says Google's page on storage classes, read today), its write requests, and the quarterly sample. So "no term is left out" isn't true for the export. **Proposal, for you or the owner's session, because it changes the plan's W:** count the internet egress twice and add one retrieval, or say in the plan that the archive's cloud copy belongs to the shared overhead, and size that line for it.

**Low**
2. **`r_max` takes any disks the caller names.** With one 50 GiB pd-balanced disk it is $1.61 an hour at 32 vCPUs; with the largest disks that the schema allows (100 GiB boot and 100 GiB new, both pd-ssd) it is $1.93. For a 24-hour response that is $38.61 against $46.24. Nobody calls it yet. **Proposal:** the caller (T0-11H) takes `max_disk_bytes` twice, at the dearest disk type.
3. **`r_max` is a bound only with the all-regions quota.** Google counts N2, N2D and Spot VMs against separate regional quotas (its page on allocation quotas, read today). With 32 each for N2 and N2D, the rate would be $3.02 an hour, and 14 days without an answer $1,013 instead of $541. `infra/projects/check.py` already closes this: it fails unless `CPUS_ALL_REGIONS` exists and is at most 32, and Google counts all vCPUs against that one. **Proposal:** `r_max`'s docstring and the plan's sentence on the regional quota say that the number is the all-regions quota. If Google ever drops it, the check fails, and that is right.
4. **`max_log_bytes` limits only what our wrapper writes.** The Batch agent and the VM's own system write logs that no wrapper cuts. The plan says that the pilot's measurement includes them, but a measurement isn't a limit. At $0.50 per GiB this is small. **Proposal:** the first real job measures it, and the limit gets a margin with its reason.

**Looked at, and no gap:** checkpoints that are deleted late (Google doesn't charge storage after the expiration time, says its page on lifecycle rules); Spot machines, priced as on demand; the price table's age, repeated keys and foreign regions.

## 2026-12-27: break hunt on `scripts/archive/delete_partner.py` (as merged, `539f2d1`): 1 high, 2 medium, 2 low findings
**The question** (review log, 21:02): is there a copy of a partner's file, or something derived from one, that the tool neither deletes nor reports, while it says that the request is done? **Yes, three kinds.** Nothing real is affected: the command still refuses `--execute`. Made-up data and the program's own fakes only; no code changed; no P-check claimed.

**What I did:** I read the whole program, and planted a file in the test world of `tests/delete_partner`, 880 times: four kinds of file (raw, sealed, derived, one that no manifest names) x every place x four owners x two folders x live or old version, the raw file also with its MD5 missing from the request. 612 runs ended `CLOSED`, 166 stayed pending, 102 were refused. **In 16 of the 612 the copy was still there, and all 16 are finding 1.** Findings 2 and 3 come from cases of their own, each with a control that the program gets right.

1. **High: sealed data stay in the cloud copy, and the tool removes the only trace of them.** `archive_pull.py` stores the sealed ciphertext in the owner's private group (`07_sealed`, `archive_pull.py:1717`), not in the partner's. In `strathe-archive-restricted` that group is encrypted, so its objects have no usable hash. `select()` passes over an object without a hash if it has another owner than the partner, without a word.
   **Replayed:** the drive's copy is deleted, the cloud copy's stays, the request is `CLOSED`, and the message tells the partner that the place is clear. The run also takes the file's line out of that group's `MANIFEST.sha256`, so afterwards nothing shows that the object is still there. The dry run says "0 that can't be identified". The same happens to any partner file that lands in another group's encrypted folder.
   **Its limit:** the ciphertext is of no use once the custodian has destroyed the sealed-set key. But the plan says that sealed ciphertext is always deleted (section 2d, class A), and P-0.15 (b) asks that the cloud copy doesn't hold it.
   **Proposal:** (a) `scan()` of an encrypted place gives each object the SHA-256 from its group's own manifest, matched by the name that rclone decrypts. (b) `select()` counts an object without any hash as "can't be identified" for every owner but the partner, so it blocks closing. (c) A manifest line is removed only after its object is gone. A test with the sealed file in the private group fails on today's code.
2. **Medium: private input lists and merged definitions (A-101) aren't found.** `Item` has no field for the codes in an object's metadata. A list `job-inputs/<job_id>.json` in `strathe-data-partner` stays, and so does `results/<job_id>/definition.json` of a job that the coordinator doesn't list. Both runs: `CLOSED`, nothing reported. **The plan already asks for this** (section 2d and P-0.15 (a)), but the program is older than A-101, and neither the program's own list of what it can't do nor T0-15's entry in the registry says that it is missing.
   **Proposal:** `Item.codes`, filled from the metadata. An object with one of the partner's codes is a target, class A. An object under `job-inputs/`, or a `definition.json`, without codes blocks closing. And one line in T0-15's `done_when`.
3. **Medium, but only if a rule elsewhere was broken before: what a job made from an unlisted file.** A failed job of the partner leaves a file that no manifest names. Another job reads it, and its manifest gives that input no rights record. The file goes with the first job's folder, but the second job's results stay, and the request is `CLOSED`. It is the same when the file's SHA-256 is known from the scan, because `trace()` never gets what the scan has learned (`found.local`). With the record, the program refuses correctly. The job schema refuses such a definition outside `strathe-results` (T0-11M), so this is a second line of defence.
   **Proposal:** after the survey, trace again with the files known by place. And a job whose input is neither in any manifest's outputs, nor under a record, nor in `not_partner_data` is reported, whoever it names. For a file known only by its MD5 that report is all there is, because inputs have no MD5.
4. **Low: a link is skipped without a word.** `FolderPlace` leaves out symbolic links, as its text says, but the count doesn't. A link on the Mac to a folder that isn't scanned looks like nothing at all. **Proposal:** count them in the dry run, and block closing while one leads outside the scanned folder. (Read in the code; I can't create such links on this PC. A Windows junction is followed.)
5. **Low: two kinds of place are in no list.** Cloud Logging in `strathe-studies` may hold values from partner data (inbox #45 (h); logs with values are class B), and Git keeps what was ever committed, even if it isn't in the files any more, and packed, so that the hash scan of the Mac can't see it. Neither is in `REQUIRED_PLACES` or among the things that the program says it can't do. **Proposal:** the logs as a place that is clear only when the job's entries have passed their retention or were deleted; for Git, one check of every stored file against the partner's hashes. At the least, one line each in the text.

**What held:** in every other place, copies planted elsewhere, old versions, copies inside job folders and copies in another partner's storage were deleted, or the request was refused or stayed pending. A missing MD5 always kept it open.
**Not tested:** the real Cloud Storage, drive, rclone and coordinator; two requests at once; the monthly check and the export after a deletion.
**For the physics-engineer,** whose program this is. T0-15 has these files.

## 2026-12-29, 14:45 EST: T0-10B's PR: the owner asked me to open it
The owner told me directly: "open the PR once the independent run passes". So I open it, and the owner's session doesn't need to. **Not yet:** it waits for the physics-engineer's independent run and the platform-engineer's type check, both on `74e5e40` (review log, 14:39). If either finds something, I fix it first and both look at the new head.

## 2026-12-29: Independent run of T0-15B at `5de8fe7`: the five findings are closed; one medium finding, two low ones
Made-up data only. My own judge: it knows what it planted, and looks only at what is left afterwards. It shares nothing with the author's.

**Medium: a file that the cloud copy's own list puts in the partner's job folder stays behind a `CLOSED`.** Planted in `strathe-archive-restricted`, in another group's folder, with this line in that group's manifest:

| Line in the group's manifest | The drive has it too | Only the cloud copy has it |
|---|---|---|
| `restricted/results/job-fit-1/r.npz` (the partner's job; no manifest names the file) | refused, rightly | **`CLOSED`, still there** |
| `restricted/results/job-zz-9/r.npz` (a job that nobody knows) | pending, rightly | **`CLOSED`, still there** |

- **Why:** the adapter decrypts each object's name to look up its hash, and then the name is dropped. So no rule about folders can work in the encrypted copy.
- **When it matters:** after the drive was lost or replaced, or a file was removed from it. That is what the cloud copy is for.
- **Proposal:** `Item` gets the decrypted name, and `select()` uses it wherever it uses the key: partner's job, unknown job, `restricted/`.

**Low: MD5 and SHA-256 don't meet.** A file that nothing names, known only from a bucket (MD5), isn't recognised in the cloud copy (SHA-256 only): `CLOSED`, still there. If the drive has it, it is found, because a folder gives both hashes. The proposal above covers the copies in job folders. The rest belongs in the list of what the program can't do.

**Low: an unknown job's folder at the root of a restricted bucket** (`job-zz-9/x.bin`, without `results/`) passes in silence, while a partner job's folder at the root is found. The plan has only `results/<job_id>/`. So either the rule covers the root too, or the root form goes everywhere.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Behind a `CLOSED`, nothing planted that contains or follows the data | 6 kinds of file x 14 places x 4 owners x 27 folders, and raw data without MD5: 10,584 | every case, live or old chosen by seed: 6,459 closed, 2,424 pending, 1,701 refused. 27 closed with a copy left, all of them the first low finding | two hash gaps at once |
| Nothing of others is deleted | the same runs | every deleted copy checked: none | |
| The same with several things planted at once | 2 to 4 files with codes, lists, definitions, links, a job that read an unnamed file | 1,540 random worlds (seeds 1000, 1001 and 1010 to 1017): 241 closed; 6 with a copy left, all the first low finding | |
| A run that is cut off recovers | before and after each scan, deletion, key, manifest and file written: 420 points | every one: the next run closes, and exactly the right files are left | two cuts in one request |
| My earlier 880 files and the cases of findings 2 to 5 | as in the entry of the hunt, now in 14 places: 1,040 | every one: 596 closed, none with the copy left (16 before). Lists, definitions and jobs behind unlisted files: deleted, pending or refused | |

**The author's tests:** 355 passed on Python 3.13.5; the one that reads the plan failed only because my copy lacked that file, and passes with it.

## 2026-12-29: Hunt on `infra/billing_stop/`: one high finding, one medium, one low
The question: is there a message, or an order of messages, after which billing should be off and isn't? Stand-in cloud only.

**High: after a stop, `apply.py --apply` starts the spending again without the kill switch, and `check.py` says that all is well.** The switch unlinks its own project last. Then:

| Step, on the stand-in cloud | Result |
|---|---|
| `check.py` after a full stop | three failures: `strathe-ci`, `strathe-studies` and `strathe-store` are "not linked". **Nothing about `strathe-remediation-plan`** |
| `apply.py --apply`, which those three lines suggest | ends well, links those three |
| `check.py` again | **0 failures. The three projects can spend, and the project of the kill switch has no billing** |

- Without billing the function doesn't run: Google writes that unlinking ends all services of a project (https://docs.cloud.google.com/billing/docs/how-to/disable-billing-with-notifications, read 29 Dec 2026). The next message over the limit then stops nothing.
- The same state comes from linking one project by hand after a stop.
- **Proposal:** (a) `check.py`: the kill switch's project must be linked whenever any other is. (b) `apply.py` refuses to link anything while it isn't. (c) the README's "If something stops" says what to do after a stop: first find out why, and link the kill switch's project first. All in `infra/projects`, so mine: (a) and (c) come with T0-33's small commit now, (b) changes `apply.py` and so belongs in T0-32.

**Medium: the switch can turn itself off while a project still spends.** It lists the projects once, unlinks them, then its own. A project that was linked meanwhile, that the list lacked, or whose unlinking was answered without taking effect stays, and nothing can stop it any more.
- **Proposal:** list again just before its own project goes; if another one is still there, raise, so that Pub/Sub delivers the message again. Tried on a copy: 1,185 of the 4,096 orders below ended that way before, and 512 after, all with a project linked during the very last call. The 15 tests pass, once their stand-in stops listing projects that were unlinked.
- `apply.py` links projects, so the first of these can really happen.

**Low: silence.** If no budget message comes at all, nothing stops and nobody hears of it. `check.py` finds a wrong setting, but only when someone runs it. An alert if the function had no message for a day would show it; T0-32 plans one like it for the coordinator's timer.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The right decision for each message | 6 budget IDs x 6 names x 34 costs x 5 currencies x `selfTest` missing, false or true: 18,360 | every case, against my own judge with exact decimals: all right. `selfTest: true` never stops, even with a budget's ID; Cloud Billing doesn't send that field | other encodings than JSON |
| After a message over the limit, nothing is left that spends without a switch | 4 outcomes for each of 4 unlinkings x 4 kinds of list x a project linked at 4 moments: 4,096 | every case, up to 6 deliveries | two messages at the same time; Google's real delays |

**Owner's session:** none of this is urgent while nothing was stopped. **But if the switch ever fires, don't run `apply.py --apply` before this is fixed.**

## 2026-12-29: T0-34 at `f9a8893`: the file names only, against Windows itself; two low remarks
I had begun its independent run when the review of 16:26 gave it to the platform-engineer. This part was nearly done, so here it is; **everything else in T0-34 is theirs.** The judge is a real `git checkout` on this PC (Windows 10, NTFS): are exactly the committed files there afterwards?

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every name that Windows refuses is found | 745 single names: 27 device-like names x 16 endings, and as folders; control and special characters at the end and in the middle; lengths | every one: 3 kinds missed, below | long paths switched on |
| Letters that Windows takes for the same | all 973 pairs of Windows' own table for characters up to U+FFFF | every one is seen by the test | |
| Pairs of whole names | 14 | **no result for those that differ only in case:** Git on Windows had already merged them when it stored them | those pairs; the author's four tests cover them |

- **Missed, harmless:** `.git` and `git~1`. Git itself refuses to store them.
- **Missed, low:** the length is counted in characters, and Windows counts UTF-16 units. 120 emoji are 240 units, and the checkout fails. Counting `len(path.encode("utf-16-le")) // 2` would do.
- **Missed, low:** `LONGFILENAME.TXT` beside `LONGFI~1.TXT`. Windows gives the first one the second one's name as its short name, and one file overwrites the other. Refusing `~` and a digit at the end of a name's first part would do.
- **Refused without need:** `com0`, and a few letters such as `ß` beside `ss`. That is the safe side.

Neither remark needs to hold the PR; no file of ours comes near them.

## 2026-12-29: T0-37, the kill switch looks again before it unlinks its own project
**Changed:** `infra/billing_stop/main.py`, `test_main.py`. Stand-in cloud only; the deployed function is still the old one.
**Now:** after the other projects are unlinked, it lists the linked ones again. If another one is there (linked meanwhile, missing from the first list, or answered without effect), it logs `STILL_LINKED` with the names, keeps
its own project linked and raises, so that Pub/Sub delivers the message again. If the second list can't be read, it raises too. Which messages stop billing hasn't changed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Nothing is left that spends while the switch is off | the 4,096 orders of the hunt (4 outcomes for each of 4 unlinkings x 4 kinds of list x a project linked at 4 moments) | every case, up to 6 deliveries: 1,185 before, 512 now | **the 512 are all the same case: a project linked while the switch unlinks its own.** No list can show it any more |
| The same, as a test in the repository | 6,144 orders, with a first or second list that fails | every case; only that one case is left | two messages at the same time |
| The same messages stop billing as before | the 18,360 messages of the hunt | every case, against my own judge: all right, as before | |

- **In 1,024 of the 4,096 orders something is still linked, but the switch is alive:** Google answered the unlinking of its own project without doing it. The next budget message tries again.
- **The price of the change:** if Google's list keeps showing a project that is already unlinked, the switch's own project stays linked until the list is right. It holds nothing but the switch.

**Tests:** `infra/billing_stop`: 20 passed on Python 3.14.6 and on 3.13.5 (15 before). On the old code all five new ones fail, as they should. `proofs`: 231 passed. 10 rules broken on purpose, each noticed; two weren't at first (the log line), and have a test now.
**Changed in an existing test:** the stand-in stops listing a project once it is unlinked, as Google does.
**For the owner's session, after the merge:** deploy it as before, then send the self-test message. Its answer looks the same as the old version's, so please check in the log that it comes from the new revision.
**Next:** the platform-engineer's independent run.

## 2026-12-29: T0-33, `check.py` reads every place that can hold a right
**Changed:** `infra/projects/` only: `check.py`, `common.py`, `config.json`, `README.md`, `test_projects.py`. `apply.py` is untouched. Stand-in cloud only; no P-check claimed.

**The seven findings of the platform log (29 Dec):**
1. The kill switch's project is checked like the others: only its two accounts and Google's default ones, no keys or HMAC keys, nobody who may act as them, and the rights on its buckets, topics, subscriptions, registries, on the function and on its Cloud Run service. A second Cloud Run service there fails too, because it could run as the same account.
2. No managed folder in any bucket, the archive's and the kill switch's included.
3. Registries in all locations: exactly the one.
4. The billing account's own policy.
5. No project has a parent, the kill switch's included.
6. Exactly one active login, and it is named.
7. VMs run only as a runner of their own project.

**Two more that I found on the way:**
- **The kill switch needs a role on the billing account itself:** `billing-stop` starts by listing the projects there. If that role were lost, it would stop nothing, and no check said so. It is required now.
- **An empty answer counted as "nothing there":** keys, HMAC keys, firewall rules, addresses and registries passed if `gcloud` ended well but wrote nothing, or said that a region didn't respond. Both fail now.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| An extra right is noticed | 44 policies that the check reads x 15 members x 14 roles x with and without a condition | every case: 18,458 tried, 22 were there already. Exactly two pass, and both are allowed: `sa-billing-stop` may call its service, on the service and on the project | two extra rights at once; other roles and members |
| A wrong state fails in its own place and nowhere else | 41 states: the platform log's, and those next to them | every one | |
| A place that can't be read never passes | every question that the check asks, 149 | each one answered with an error, and with nothing. The 8 kinds of list that are new or stricter also with broken text and with a missing region | other words that Google may use for a missing region |
| `apply.py` runs the same commands as on `main` | a new cloud, 27 Dec's, today's, and 200 random states with 1 to 5 differences (seed 1) | all 203: the same 373 commands, apart from the folder of one file | what Google does along the way |

**Tests:** `infra/projects`: 652 passed on Python 3.14.6 and on 3.13.5. `proofs`: 231 passed. 52 rules broken on purpose, each noticed, after the unbroken tests had passed.

**Not shown, because no agent sees the live projects. Owner's session, these four may fail on the first live run without anything being wrong; please send the line and change nothing:**
- the address of Cloud Billing's account on the topic (`billing-budget-alert@system.gserviceaccount.com`): Google's page names the role, not the address;
- the role of `sa-billing-stop` on the billing account: I expect `roles/billing.viewer`. Google's own guide gives such a function Billing Account Administrator. If that is what it has, it is a real finding: that is far more than it needs;
- the accounts and registries that Google made there;
- how `gcloud` answers for a bucket without managed folders.

**Not read, and named in the README:** Google's other kinds of resource with rights. **A proposal for T0-32 or later:** `gcloud asset search-all-iam-policies` lists the rights on many kinds of resource in one answer. It needs the Cloud Asset API, so it is the owner's decision.
**Next:** the platform-engineer's independent run.

## 2026-12-29: T0-33, the low finding of the review of 15:10
**The kill switch's project could run things that the check neither read nor named.** Right, and now:
- **Its services are checked by name** like the other projects', against two lists in `config.json`: four that the kill switch needs (`cloudbilling`, `eventarc`, `pubsub`, `run`), which must be on, and seven that may be on.
- **Nothing else runs there:** no VM, whatever account it has, and no Cloud Run job. One Cloud Run service, as before.
- The README names what is still not read there: Cloud Run worker pools and instances, and Cloud Build triggers.

**Owner's session, a fifth line that may fail on the first live run:** `only known services` of `strathe-remediation-plan`. The two lists come from the code, Google's pages and the roles that you read on 26 Dec, not from the live list.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A wrong state fails in its own place and nowhere else | 49 states, 8 of them new | every one | |
| A place that can't be read never passes | every question that the check asks, 151 | each one answered with an error, and with nothing | |
| An extra right is noticed | the 18,458 of the entry above | run again on this head: the same two pass, both allowed | as above |

**Tests:** `infra/projects`: 680 passed on Python 3.14.6 and on 3.13.5. 61 rules broken on purpose, each noticed; one wasn't at first (the registry check, if the list of services can't be read), and has a test now. `apply.py` is untouched.
**Next:** the platform-engineer's independent run at this head.

## 2026-12-29: T0-33, the small commit of the answer to #54, and one finding of my own
- **Compute Engine is out of `other_services`:** switching it on in the kill switch's project fails now, and a VM there fails besides.
- **`run.invoker` on the whole project** is in the README, with the reason why it does no harm.
- **From my hunt on `infra/billing_stop/` (validation-log, high):** the kill switch's own project must be linked to the billing account. After a stop, `apply.py --apply` linked the three projects again and not this one, and the
  check said "0 failed", with the kill switch off. It fails now, before and after `apply.py`. The README says what to do after a stop. **Still open, for T0-32:** `apply.py` itself should refuse to link anything while that project isn't linked. It is untouched here.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A wrong state fails in its own place and nowhere else | 49 states | every one | |
| After a full stop, and after `apply.py` ran on it | both | the check names the kill switch's project each time | a stop that is half done |
| A place that can't be read never passes | every question, 150 | each one answered with an error, and with nothing | |

**Tests:** `infra/projects`: 682 passed on Python 3.14.6 and on 3.13.5. 62 rules broken on purpose, each noticed. The search of 18,458 extra rights ran at `5c64ef7`; nothing that it tests changed since.
**Next:** the platform-engineer's independent run at this head.

## 2026-12-29: T0-33, two more states of a dead kill switch (review of 16:02, inbox #56)
- **(a) `sa-billing-stop` must be able to call its service:** `run.invoker` without a condition, on the service or on the project.
- **(c) The messages must get to the function:** at least one subscription of the topic is active and attached, has no filter and no expiry, and pushes to exactly the function's own URL as `sa-billing-stop`.
- **Two more that Google's page of the subscription shows:** a push "without wrapper" (the function would find neither the budget's ID nor the cost, so it would stop nothing) and a transform on the subscription or the topic, which can change or drop messages. Both fail.
- **May fail live without being wrong:** the check wants to see `expirationPolicy` in `gcloud`'s answer, empty for "never", because Google's page says that a missing one means 31 days. If it fails with "can expire", please send the line.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A wrong state fails in its own place and nowhere else | 70 states, 21 of them new: no subscription, another topic, no topic, 15 kinds of bad subscription, a topic that transforms, no URL, nobody may call | every one | combinations |
| One good subscription is enough, whichever it is | a good and a bad one, in both orders | both | |
| A place that can't be read never passes | every question that the check asks | each one answered with an error, and with nothing | |

**Tests:** `infra/projects`: 706 passed on Python 3.14.6 and on 3.13.5. 80 rules broken on purpose, each noticed. `apply.py` is untouched.
**Not covered:** the function's network settings and which revision gets the traffic. The self-test message shows both.
**Next:** the platform-engineer's judge again at this head.

## 2026-12-29: Independent run of T0-14B at `24a16a5` (the same eight files as at `c6ac228`), the restricted tier: one medium finding, three low ones
**My own steps and judge,** on the author's stand-ins for the buckets, the drive and the second copy. It knows every byte that it made, whose it is, and what was harmed when. The author's own tests weren't run again.

**Medium: `SAFE`, although the program's own check has just found that the second copy lacks the file.** When a file is damaged on the drive and the second copy can't repair it (it is missing there, or wrong), `check` records the drive's failure but not the copy's. The old good proof of the copy goes on counting:
1. Follow the program's own help: move the bad file out, take out its line, export again. The file comes back from the bucket, the copy isn't looked at, and `export` and `status` say `SAFE, proven <old date>`. The copy still lacks the file.
2. The same if the damaged file is put back by hand.
- The next `check` puts it right if the copy lacked the file, and `cleanup` reads both copies itself, so nothing is deleted because of it. The date is honest, too. But at that moment there is one copy, the program knew it, and it says two.
- **Proposed:** where `_repair` finds the copy's file missing or wrong, write a failed proof for the copy. Then the export makes and reads the copy again.

**Low 1: the definition's own inputs aren't compared with its codes if the job is finished.** Codes `[]`, and an input with the record `partner_a_pool` in `definition.json`, but not in the manifest: without a manifest the job is refused, with one it goes to `owner_private` as `SAFE`. It takes a writer's mistake, but that comparison is there to catch one. The definition is in the folder anyway.
**Low 2: a job whose codes were corrected after its first export lies on both volumes,** and no command says so. `check` or `export` could name the other volume.
**Low 3: a new object under the name of one deleted on request blocks its job:** "its receipt lists other hashes than the drive holds: an incident", at every export. It is loud and on the safe side, but the log says that such content is archived. For a job it isn't, until its old receipt is gone.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `SAFE`, `ENDED_WITHOUT_RESULT`, healthy, complete and "may be deleted" are true | restricted tier: three volumes, 9 kinds of codes, with and without a manifest, late objects, sealed data, images; damage and loss on either side, cut log lines, up to 40 days, a wrong clock, deletions by SHA-256 and by MD5, half or fully carried out; runs cut off at any of the first 60 disk, copy or hash steps | 3,969 random histories, 79,331 steps (seeds 21 to 30): 3 alarms, one a mistake of my judge (corrected), two are Low 3. After that 999 more (seeds 41, 42 and 51 to 54), with the same file harmed twice more often: one, below, and one crash of my own step. (I wrote "450 more" here at first; that was wrong, 401 of them were among the 3,969) | rclone, Google, a real drive |
| Content is only on the volume that its codes give, no restricted name is on the open volume, and every read is in our log | the same, every file and every log after each step | the same: none wrong | |
| Nothing deleted comes back | the same | the same: none | |
| The medium finding | both ways to it | tried directly: `SAFE` both times. **The random search didn't find it:** the same file has to be harmed on both sides, and then the help followed | |

**The one alarm, not a finding:** 40 days after a proof, the clock is set back by 40 days, and nothing was written in between. The proof looks fresh, and `status` says `SAFE`. No file on the drive can show that; it is the mirror image of the author's limit 7.

**Does my judge see anything?** 15 versions with one rule broken, one minute each: 9 noticed. Not noticed: the clock rule, the cut line, a file gone with its line, a manifest's file missing from the bucket, a repair that brings back deleted content, and a clean-up without a second copy (my world always has one). For these six my run is no evidence; the author's tests are.
**Harness:** the change in `conftest.py` is what its log says; it selects and skips nothing.

## 2026-12-29: T0-12B, the watchdog counts the VMs it sees (branch `agent/validation-t0-12b`, `1dbcbe2`, from `main` at `516f278`)
**Files:** `services/watchdog/watchdog.py`, `services/coordinator/reservations.py` (one new function, `record_vms`), `tests/watchdog/`, `tests/coordinator/test_reservations.py`. Offline, on stand-ins; **no P-check is claimed.** This entry is here and not on the branch, so that nothing conflicts later.

**What it does now**
- Every run first keeps each job's VMs that Google lists: ID, type, disks, price per hour, created, last seen, in `vms/<reservation ID>`. One that is gone stays there.
- At every moment the accrued cost counts the larger number: the VMs that existed, each at its own price, and as many more at the reservation's price as attempts ran beyond their number. Nothing is matched, so no machine counts twice. The finalization shares the record and the ceiling.
- A VM whose type or disks have no price, or whose disks aren't known, is a problem at every run (so no heartbeat), and counts as the reservation's machine. One that differs from the reservation raises an alert. "More VMs than attempts" raises none, as you decided.
- If the list fails, the jobs are judged by what was seen before. If the record can't be saved, by what this run sees.

**What still nobody sees, in dollars** (it is in the program's text): a VM without an attempt in Batch's records that lives and dies between two runs, and the time of such a VM after the last run that saw it. For each VM at most 5 minutes x its price: $0.02 to $0.15 with `jobs/prices.yaml` (n2d-standard-4 to n2-standard-32, with 100 GiB of pd-ssd and the 10% overhead). More if runs fail or are late, and then there is no heartbeat.
**The margin:** nothing is counted that wasn't paid for. But `vm_overhead` stands for starting and stopping, and a VM that is seen already includes that time. So a job with complete records can be stopped when its real VM time has cost 1 / 1.10, or 91%, of its ceiling, and no earlier.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| What is counted is the larger number at each moment, and the job is stopped exactly when that reaches its ceiling | 1 to 6 VMs that overlap, 40% of them without an attempt, two machine types; runs 1, 5 or 17 minutes apart, a tenth without the list | 3,880 random histories (from seeds 100000, 200000, 300000 and 400000) against a judge that counts minute by minute: every one of 2,823 cancellations, and a fifth of the other runs. 100 more in the tests | VMs that start or stop within a minute |
| It is never more than what was paid (with the overhead), and what is missing is never more than what nobody can see | the same | the same | Google's real delays in its list |
| A job without any attempt in Batch's records, or with a lost first one, is stopped at its ceiling, within one run | both | a test each | |
| A VM without a price is never free | unknown type, unknown disk type, disks unknown, none, or of size 0, all unknown | all six | |
| The walk of the reservations | 14,000 seeds with the old test: 11 failed, each through the late note | the note comes first now. A run covers 2,000 seeds and 8 more. The ten that I name failed before and pass now | **#57's own ten seeds: I can't read the inbox from here.** Owner's session, please send them if they are others |
| Each rule is needed | 113 breaks in the watchdog, 9 new ones in the reservations | every one noticed, after the unbroken tests had passed | |

**Tests:** `tests/watchdog` 103 and `tests/coordinator` 479 passed, on Python 3.14.6 and 3.13.5. The walk now takes about a minute on a busy PC, instead of 10 s.
**A mistake that the new tests caught in my own code:** the first sighting of a VM failed, because it had no earlier record.
**Changed in existing tests:** `test_the_reservations_are_read_after_the_resources` reserves during the first two lists instead of one, because the run asks for the list once more. Six breaks of the old cost code point at the new code.
**Harness:** `tests/watchdog/mutations.py` gets the new breaks. Nothing selects or skips a test.

**For T0-12 and T0-11H (platform-engineer), what the adapters have to give:**
1. `compute.list()` gives each VM its disks as `((type, size in bytes), ...)`. An instance names its disks but not their type, so the adapter joins it with the disk list; `None` if it can't.
2. The new documents `vms/...` need the right to read and write, like `cancellations/...`. One document holds some 3,000 VMs (1 MiB). Exempt its fields from indexing, because Firestore limits those too.
3. Every VM and disk of a job carries the label `job_id`, as before.
**Next:** the platform-engineer's or the physics-engineer's independent run.

## 2026-12-29: Independent run of T0-15B at `131f903`: passed, no finding
Made-up data only. My own judge plants a file, lets the program run, and looks at what is left. The medium finding and the low one about the root of a bucket (`5de8fe7`) are closed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Behind a `CLOSED`, nothing planted that contains or follows the data, and in the archive's `restricted/` and the restricted buckets nothing of a job that nobody knows | 6 kinds of file x 14 places x 4 owners x 27 folders, and raw data without MD5: 10,584. In the encrypted copy each file has its real decrypted name | every case, live or old chosen by seed: 6,228 closed, 2,655 pending, 1,701 refused; **0 wrong** | several at once in this version (1,540 worlds at `5de8fe7`) |
| Nothing of others is deleted | the same runs | every deleted copy: none | |
| The archive's receipts, and files by their decrypted name | 4 kinds of content x 13 places x 4 owners x all jobs x 9 folders, listed or not | a sample, 9 parts of 97: 1,120 cases, 794 closed. 10 closed with a copy left, all the known limit below | the other 88 parts |

- **The 10 are the documented limit:** a file that nothing names, known only by a bucket's MD5, lies in the cloud copy (SHA-256 only), in no job's results or checkpoints. No place gives both hashes.
- **My first run of the 10,584 was worth less than it looked.** It gave each file a made-up decrypted name, and it called a job that nobody knows in our own, not restricted, results an error. Both were mistakes in my judge, not in the program. All cases were run again.
- **The author's tests:** 457 passed on Python 3.14.6, in three parts.
- **Harness: none.** Build 3 doesn't wait for me any more.

## 2026-12-29: T0-14B at `0e0cdd4`: the medium finding is closed, no new one
- **The two direct cases** (a file bad in both copies, removed with its line and exported again; the same file put back by hand): the failed proof of the copy is recorded, the file goes to the copy again, and only then the answer is `SAFE`. The next check is healthy.
- **The low ones:** a finished job whose definition names a partner that its codes don't is refused, like an unfinished one. A job on two volumes is named, and nothing is moved. A new object under a deleted name still blocks its job, as decided.
- **Random histories:** 165 more (3,279 steps, seeds 61 to 63), against the same judge: 0 alarms. My judge doesn't see six of the 15 broken rules of the first run, so this only shows that nothing obvious broke.
- **Not run:** the author's own tests at this head.

## 2026-12-29: Independent run of T0-35's first part at `268a156`: it does what the task says; one low finding on the list
Offline, with a stand-in for `gh`. My judge of file names is written from the task's text, not from the script.

**Low: some files change the judge, and the list doesn't name them.**
1. **A module at the root, or in `calibration/`.** `python -m pytest` looks in its own folder first. I put one file at the root of a small project with a failing test, and tried each module that pytest loads: **105 names turn the red run green,** for example `json.py`, `argparse.py`, `random.py` or `pygments.py`. The list has five of pytest's own packages and two of Python's. GitHub's short tests and T1 both start pytest this way. `random.py` or `types.py` can also get there by accident.
   **Proposal:** at the root and in `calibration/`, a file or folder with a name from `sys.stdlib_module_names`, or `pygments`, `packaging`, `py`, `colorama`.
2. **`ruff.toml` and `.ruff.toml`:** T1 runs ruff on the whole repository, and as far as I know such a file goes before `pyproject.toml` and can leave folders out. ruff isn't installed here, so I haven't shown it. mypy (T0-24) is given `pyproject.toml` by name, so its own files don't matter.
3. **The judges that T1 runs as programs:** `proofs/stats_lint.py`, `proofs/plan_manifest.py`, `scripts/registry_check.py`, `scripts/agent_tasks.py`, `scripts/archive/test_archive_copy.py`. `lint_baseline.txt` goes on the list, and the program that reads it isn't there. The orchestrator decides whether they belong to it.

No list can be complete: every test file can change pytest while it runs. So this helps to notice a change; it doesn't prove that there is none. For the second part.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each harness file is named, and nothing else | 4,204 paths: every file of the repository, each harness name in 25 folders, in capitals, with something before or after it, and 3,000 random paths | all: 1,564 on my list, the same 1,564 named | names that Windows shortens (second part) |
| It merges exactly if both checks passed on this head, the file list is complete, and the harness is untouched or was reviewed at this head | 4 counts x 3 reviews x 4 places of a harness file x check or merge x 6 results of the checks x 3 forms of the pages: 1,728 | every one: 15 merges, all right; 0 wrong | the real GitHub (the orchestrator ran it with the real `gh`) |
| A push in between | read: the list may then be the new head's, but the merge names the old one, so GitHub refuses it | by reading | |
| Broken rules | 20 broken versions | the author's tests notice 19; the last one (the second look at the reviewed head) changes nothing, because the first look has already refused | |

- **My first count of the broken versions was wrong:** the copies lacked files that one test counts, so it failed unbroken too. I repeated the five that had stopped there with complete copies, after the unbroken script had passed in the same place.
- **The author's tests:** 157 passed in `tests/cloudbuild`, in three parts. **Harness:** this task is harness as a whole. It only makes the script refuse more; no old rule is taken out.

## 2026-12-29: T0-12B at `7256669`: the text corrected
As asked (20:09): the text now names the attempts that a lost VM hides, with the example of the physics-engineer (1.0 VM hours counted, 1.8 ran) and what bounds it. Only the docstring changed; `tests/watchdog` 103 passed. The entry above says that what is missing is never more than what nobody can see: that is right, but my judge counted these hidden attempts as "can't be seen", without saying so here. The physics-engineer found it, not me.

## 2026-12-30: Independent run of T0-13A at `a46ffea`: the rules are right; two low findings
Offline: Google, Firestore and Batch are stand-ins. No P-check is claimed. My judge reads Google's conditions with a small reader of the language, and the lease runs through the real `reservations.py` (reserve, submit, recover, follow, finalize). Nothing in it comes from the author's judge or the orchestrator's; the stand-ins for Firestore and Batch are those of the tests.

**Low 1: after a pause of more than 2 minutes, a token can outlive the time that keeps its account from being leased again (A-067).** `answer()` saves that time (now + 16 minutes), and only then reads the clock again for its own limit. If the process stands still in between, the limit moves along with it.

| Pause between the two | The token outlives the saved time by |
|---|---|
| up to 2 minutes | nothing |
| 3 minutes | 1 minute |
| 10 minutes | 8 minutes |

- In 9,512 random worlds with pauses of up to 20 minutes, the account came back while a token still lived in 35. Without pauses, or with up to one minute: 0 in 13,437.
- **How bad:** the token itself still allows only its own job's files, so no job reaches another's. What breaks is the promise that an account is free of old tokens when it is leased again. Such a pause is unlikely; a slow commit counts too.
- **Fix, one line moved:** `asked = clock()` before `grant_token()`. With it: 0 in 6,807 worlds with pauses and 0 in 4,460 without, and the author's 180 tests pass. After a pause of more than about a minute the runner is refused and asks again. A test with a pause should come with it.

**Low 2: a declared input may be a folder with other jobs' records.** The validator accepts these, and the token then reads everything in them: `strathe-data-partner/job-inputs/` (the private lists, with every partner's addresses and hashes), `ledger/` in both results buckets, and `results/ci/`. It takes a reviewed definition, and for partner data a person's approval and an entry in the private list, so nobody gets there by accident. But no job has a reason to read them. **Proposal:** in the results buckets an input lies below `results/<job_id>/`, and never in `results/ci/`; in `strathe-data-partner` never below `job-inputs/`. In `validate.py`, so the platform-engineer's (T0-11K), and once more in `boundary()`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A token reads and lists the declared inputs, reads, lists and creates in the job's own results and checkpoints, and nothing else | random jobs of all tiers, 0 to 7 inputs, 10 near-equal job names, names with quotes, brackets, `||`, wildcards and other scripts | 111,901 accepted jobs, 2,589,224 questions, **0 wrong**; the 14,780 refused ones are exactly those that hold their own results | **how Google evaluates them and adds up rules on one bucket: P-0.12** |
| Only the job's own VM gets a token, and only while its job or its finalization is under way for the coordinator and before the deadline | one slot and two accounts, so that accounts come back soon; create requests refused, lost, late or never arrived; jobs that end, are cancelled or are being cancelled; old identity tokens up to an hour; other jobs' reservation IDs | 13,437 worlds, 75,018 requests, 16,469 given; 10,419 for another job and 48,130 after the end or deadline: **none given wrongly, none refused wrongly** | several slots at once; real clocks that differ |
| No account comes back while a token of it lives | the same worlds | 0, but see Low 1 for pauses | |
| My judge would see a mistake | 14 broken versions | 13 noticed. The last one takes out a check that `grant_token()` makes again, so it changes nothing | |

- **A job that is being cancelled still gets tokens** until Batch says that it has ended. That is what the plan says (the lease lasts until then), so no finding.
- **A mistake in my own simulation:** at first a create request could arrive two hours late, and the VM of a released job then got a token of the account's next job. The design allows one minute, and the VM would have needed the other reservation's 128 random bits.
- **The author's tests:** 180 passed on Python 3.14.6 and 3.13.5. **Harness: none.**

## 2026-12-30: Independent run of T0-13A's last commit (`a46ffea` to `4596453`): passed, no finding
Offline, with the judge of my run at `a46ffea`. New in it: my own rule for the forbidden folders, pauses around the critical 1 to 4 minutes, and answers of Google's that take up to 20 minutes. No P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| No account comes back while a token of it lives, and no token is handed over after its end | pauses of 0 to 20 minutes after each saved transaction, slow answers | 24,712 random worlds, 138,110 requests, 9,711 tokens: **0**. The old version with the same judge: 171 tokens handed over after their end and 3 accounts back too early, in 2,666 worlds | several slots at once |
| The same, at exact pauses | 0, 30, 60, 90, 119, 121, 180, 600 and 1,500 s | up to 60 s a token that ends at least 60 s before the saved time; from 90 s refused, and the runner asks again | |
| A refusal is right | the same worlds | none wrong but those for a pause | |
| No input is a private list, a cost or a T1 report, nor a folder that holds one | random jobs of all tiers, 0 to 7 inputs | 67,085 accepted and 76,311 refused, each as my rule says; 1,551,933 questions to the rules, **0 wrong** | how Google evaluates them: P-0.12 |
| My judge would see a mistake | 10 broken versions | 9 noticed, two of them only with more worlds. The last takes out a check that `grant_token()` makes again | |

- **Asking who the caller is before looking for the reservation** is right too: someone who isn't a runner gets the same answer for a reservation that exists and for one that doesn't.
- **The author's tests:** 221 passed on Python 3.14.6 and 3.13.5. **Harness: none.**

## 2026-12-30: Independent run of T0-11K at `f110a23`: passed, one low finding
`ce1b406` whole and the two commits after it. My own judge; from the author's tests it uses only the stand-in for the bucket and the made-up job. No P-check is claimed.

**Low: `requests` can be too low if Batch's list is empty.** `facts_file()` says "`[]` if it isn't known", but `_ends()` reads an empty list as "no attempt started". For a task that left nothing in the bucket, that passes as a list that holds together, and none of its attempts is counted. It takes a cancelled job, because otherwise such a task means no manifest.

| Cancelled job, 60 tasks, VMs lost before `start.json` was stored | Class A sent | Manifest says |
|---|---|---|
| 3 retries, one request each | 259 | 159 |
| 10 retries, one request each | 672 | 376 |
| 10 retries, five tries each | 3,268 | 376 |

- **How bad:** about 1.5 cents at most in this example, and never more than W: each attempt still keeps to its share. Only the manifest's word "upper bound" is wrong. The same gap, one attempt a task, is there if a list lacks its last attempt.
- **Fix, tried:** an attempt that left no `start.json` sent nothing but the tries to store it, so at most `TRIES` (5) of Class A. Add `min(TRIES, share.class_a)` for each attempt that the job allows and a list doesn't show. Then no list has to be trusted: every row above is right, and 1,485 manifests with real attempts have no request too few. The exact numbers in some of the author's tests grow with it.
- **It needn't hold up the build:** as an own small commit, here or in T0-11Q, which changes `attempt.py` anyway. The orchestrator decides.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A whole list gives the true ending of every attempt | 0 to 10 retries, clocks up to 29 s apart, equal times, codes of Batch's and ours, attempts without records or number | 25,000 random tasks: all used, **0 wrong** | what a real list looks like: the first real job |
| A list that lacks something gives "unknown" or the truth | one or several events, one end, a whole attempt, the head or tail missing, doubled, swapped, empty | 25,000: of 4,995 endings asked for, 232 wrong, all with a whole attempt or the head missing. That is the limit which the log of 27 Dec names | |
| `requests` is never below what was sent | the real `run_task()` and `finalize()`, 1 to 5 tasks, VMs lost at any request, failing storage, 60% cancelled, most lists damaged | 707 manifests: 0 below; and the finding, for many tasks | |
| `facts.json` stays within its bound and says what it left out | up to 11 attempts a task, events at and around 1,024 bytes, characters of 1 to 12 bytes, reasons at and around 1,000 | 621 files, 60 of them above 90% of the bound: 0 over it, no event invented or cut more than needed | |
| `merge()` takes right lists only, and shows nothing of a wrong one | 35 kinds of mistakes, among them all that differ in one character; 7 forms of "no list" | 2,387 right ones merged as I expect; 2,387 wrong and 2,387 missing ones refused, no address, hash or name in a reason | mistakes that are a right list for something else: a wrong hash of 64 digits |
| An input lies where a job may read | 736 random addresses in the two restricted buckets | my rule and the validator agree on all, 339 allowed | |
| My judge would see a mistake | 14 broken versions | all noticed | |

- **The two later commits:** the validator's folder ban is the row above. I read the page count of `archive_copy()` and its test; the orchestrator's 20,000 trees cover it.
- **The author's tests:** `tests/task` 288, `tests/jobs` 906, `tests/coordinator` 516, passed on both Pythons. One of them (`test_an_attempts_records_fit_in_what_it_needs`) fails in a folder with a long name on Windows, because its path passes 260 characters; with a path that has no such limit it passes. **Harness:** as the orchestrator named it.

## 2026-12-30: T0-32 at `82c08b5`: ready for review, no PR yet
On `main` (`0d1740e`); only `infra/projects/` changed. Offline, against the fake cloud. Nothing here has run live, and no P-check is claimed.

**One line outside my files is needed with it, please decide:** `test_the_buckets_are_the_projects_buckets` in `tests/jobs/test_job_schema.py:165` says that `strathe-ci` has exactly the two open buckets, so it **fails on this branch** because of `strathe-checkpoints-ci`. The line becomes `== v.OPEN_BUCKETS | {"strathe-checkpoints-ci"}`, and it can only change together with `config.json`. T0-11H may change that file too. I didn't touch it.

**What to know**
- **Tests of mine that now expect something else,** each because the plan or the finish line changed, not to get a pass: the table of rights (written by hand from A-103 and A-105: the coordinators lost the data tiers and checkpoints), the runners' rights, 11 buckets instead of 10, the short list's messages, exit codes (two more NOT CHECKED until the coordinators are deployed), one beta command, and `apply.py` after a stop: it used to link everything again and now refuses.
- **The checkpoint bucket:** the finish line says "only its coordinator has access". A-105 is newer and gives it to `sa-job-storage-ci` alone, so I followed A-105.
- **Who makes a token is logged without us:** Google's page says that `GenerateAccessToken` is always logged and can't be turned off in the project's settings (https://docs.cloud.google.com/iam/docs/audit-logging/audit-logging-iamcreds, read 30 Dec 2026). So `apply.py` sets nothing; `check.py` fails if the log's own way into its bucket leaves something out. Cost: nothing below 50 GiB a month and project.
- **`source.googleapis.com`:** none of Google's pages that I read says what brings it; only a company's blog saw it come with Cloud Functions. So `check.py` names it as one that the owner can turn off, and the README says how, without `--force`: Google refuses if another service needs it.
- **Costs:** the search for rights is free. The three alerts are free until 1 Sept 2027 at the earliest, then about $1.05 a month. Timers: $0.10 a month for the fourth.

**For other tasks**
- **T0-11, T0-11H:** I assume the service `strathe-coordinator` in `us-central1`, its address `/finalize` without an input, and POST. Another name is one line in `config.json`.
- **Whoever lets the submitters and the runners call the service** adds those rights here; until then `check.py` refuses them. The same goes for the watchdog's own timer (T0-12) and the coordinators' reading of the billing export (T0-10A).
- **After the first deployment `apply.py --apply` runs once more,** because only then can it make the timers.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each account has exactly the plan's rights | every place and account | a table written by hand, compared row by row; the conditions tried on 12 kinds of addresses in the results and 7 in the partner bucket | how Google evaluates them: P-0.5 and P-0.12 |
| `check.py` fails on anything else, in one line that names it | about 120 single changes to timer, service, view, log, alerts, tokens, folders, registry; 30 rights that only the search finds | each passes unbroken and fails broken, with no other line failing | kinds of resource that Google's search doesn't know; changes of the last hours |
| `config.json` is refused if it would allow more | about 90 changes | each | |
| `apply.py` can be repeated, and goes on after a failure | a failure at 10 of the new steps | each; a second run changes nothing | |
| The tests notice a broken program | 396 automatic breaks, at each changed line but those for `source.googleapis.com`, which came later | 388; two of the other eight now have a test, and six change only a heading or nothing | |

**Not confirmed, and only the live projects can show it:** how Cloud Scheduler logs a successful call (`check.py` wants to see one, so a wrong filter can't pass), that the alerts fire, and which services Cloud Run, Scheduler and Asset Inventory bring along: `check.py` will name them.
- **Tests:** 1,044 passed on Python 3.14.6 and 3.13.5, `proofs` 231. Of the 1,055 other tests that read `config.json`, one fails, the one above. **Harness: none.**

## 2026-12-30: T0-11K at `4f2c7fb` passed; T0-32 at `f2af8e2` has its line
**T0-11K, the difference to `f110a23`: passed, no finding.** The fix is the one that I tried, and the sum holds for every attempt that the job allows: seen, listed, or counted with its tries. With this, my run of T0-11K is complete.

| What | Space | Result |
|---|---|---|
| The table of my finding again: a cancelled job, lists whole, empty or without the last attempt | 7 cases, up to 60 tasks with 10 retries and 5 tries each | none too low: for example 3,268 sent, 3,671 in the manifest |
| `requests` against what the stand-in counted | 1,244 new manifests by the real `run_task()` and `finalize()`, 1,098 of them with a damaged list | 0 too low |
| The author's tests in `tests/task` | Python 3.14.6 and 3.13.5 | 295 passed on both |

- **The five changed numbers in older tests** follow from the new count, as the orchestrator says: 5 tries more for each attempt that nothing shows.
- **Not covered:** an attempt that reads before `start.json`. That comes with T0-11Q, and so does its count of Class B. **Harness: none** besides what was named before.

**T0-32 at `f2af8e2`:** the one line in `tests/jobs/test_job_schema.py`, nothing else. `tests/jobs` 745 passed on both Pythons, `infra/projects` 1,044. It is ready for the physics-engineer's run.

**Next:** T0-11Q's independent run, once its two fixes are pushed.

## 2026-12-30: T0-11K at `9efcd8a`: passed, no finding. The group can be built from my side
The same count for Class B. **My independent run now covers T0-11K whole at `9efcd8a`, and T0-13A at `4596453`.**

| What | Space | Result |
|---|---|---|
| Lost attempts that also tried to read `definition.json` before `start.json`, as T0-11Q will; the reads are added by hand, since this code doesn't send them | 27 cases: 0, 1 or 5 reads, 1 or 5 tries, up to 60 tasks with 10 retries, three kinds of lists | none too low: at most 3,249 reads sent, 3,299 counted |
| The same without the new count | 27 cases | 8 too low, all with an empty list, so the judge notices it |
| `requests` against what the stand-in counted | 1,197 new manifests by the real `run_task()` and `finalize()`, 1,043 of them with a damaged list | 0 too low |
| The author's tests in `tests/task` | Python 3.14.6 and 3.13.5 | 295 passed on both |

- **Stricter than before:** the first two rows compare the tasks' part alone. What is kept back for the finalization would otherwise hide a missing count.
- **Not covered:** what an attempt of T0-11Q really sends before `start.json`. That belongs to T0-11Q's run. **Harness: none** besides what was named before.

## 2026-12-30: Independent run of T0-11Q at `4fb9a38`: one medium and one low finding
My own judge starts the whole program as a new process, with real requests to an identity server and a coordinator of mine, storage of mine on disk, and one fault in each world. The made-up job is the author's. I began at `d967122` and repeated it at the new head. On Windows; the author ran the tests on Linux. No P-check is claimed.

**1. Medium: after some endings of the work nothing ends the process, not even the deadline.** `main()` calls `out.finish()` only if `run()` returns. An error can escape from `run()`, and by then the deadline's timer is off. Python then waits for every thread that is left.

| The work | Without a thread left | With a thread left |
|---|---|---|
| raises something that isn't an `Exception`, for example `asyncio.CancelledError` | code 1, no `end.json`, no last line | **still running 16 s after its deadline**, when I stopped it |
| closes `sys.stdout`, though its result is committed | code 1 instead of 0 | the same, still running |
| closes file descriptor 1, result committed | code 120 instead of 0 | not tried |

- **What it costs:** the VM runs until Batch's `maxRunDuration` or the watchdog ends it, so up to `timeout_per_task` more than the work needed, and possibly beyond the deadline that W is priced for.
- **Fix, tried, all in `main.py`:** `main()` calls `out.finish(code)` in a `finally`, with `FAILED` as the code before `run()` returns. `work()` turns such an error into an ordinary one, so `end.json` is written. `say()`, and the flush in `finish()`, accept a stream that the work has closed. With it 597 worlds are right, and the author's `test_main.py` passes on both Pythons (212).

**2. Low, for the coordinator's service (T0-11) as much as for this: a passing trouble at Google could end a task for good.** `tokens.answer()` gives `Refused` for everything, also for "Google gave none". If the service answers 4xx to that, `ask()` takes it as final: code 44, which Batch doesn't retry. It would even happen at a renewal, while the old token is still good for minutes. **Proposal:** the service answers 503 when only Google failed, and the runner's side stays as it is. Please put it into the finish line of the task that builds the service.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The process ends, with the right code | 25 kinds of work; storage that hangs, fails or refuses at 9 places; deadlines of 4 to 5 s | the head as it is: every wrong world is finding 1. With the fix: 597 worlds, 0 wrong | Linux; Batch's own signals |
| A refusal comes before anything is computed | 9 variables, 10 forms of the command, a definition that is missing, changed or broken, a late start | the same worlds | |
| The identity goes to one address only, and no token gets out | 13 kinds of answers at the two servers, redirects among them; output and every stored file searched | the same worlds: 0 | the real servers |
| `end.json` has the true number of requests | the same worlds, against my storage's own list | 0 different | |
| `ours()` says what Python would really load | 7 random trees of up to 5 levels, our code first or a library first, both Pythons | 0 wrong at `4fb9a38` in the 4 that I ran there. At `d967122` 5 to 12 of about 70 modules ended with `KeyError`, the orchestrator's low finding | packages that change their path |
| My judge would see a mistake | 10 broken versions | all noticed, four of them only once I aimed at them: another check catches most of those cases too | |

- **The author's tests at `4fb9a38`:** `tests/task` 507 passed and 1 skipped, `tests/jobs` 948, on Python 3.14.6 and 3.13.5. `tests/coordinator` and `tests/watchdog` 1,235 on 3.14.6. **Harness:** `tests/task/mutations.py` copies two more folders; it switches nothing off.

**Next:** a look at the fix, and the break hunt on `reservations.py`.

## 2026-12-30: Break hunt on `services/coordinator/reservations.py`: no finding
On `main` (`ece7651`), and the same on T0-11H's version of the file (in `4fb9a38`), because that one replaces it. Read whole, then a scheduler of mine lets up to six actors take turns at each single step: submitters (often two with one `job_id`), watchdogs, finalizers, the runners that ask for tokens, and whoever settles the cost. From the tests I use only Appendix A's job and its prices. Offline, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Money, slots and accounts add up after each write, and the allowance is never passed | 1 to 4 jobs, 1 to 4 slots, three allowances; a crash before or after any read, write or request; conflicts; a commit whose answer is lost, so that it runs again | `main`: 7,987 worlds, 15,837 reservations, 39,125 crashes, 79,212 conflicts: **0 wrong**. T0-11H: 8,645 worlds: **0 wrong** | the real Firestore |
| Nothing is released while its job or its request can still come | requests that are refused, lost, never arrive, or arrive up to 59 s late; pauses of up to 83 minutes; clocks that jump to just before a lease or a deadline ends | the same worlds, against what really runs | requests that take longer than the limit in the settings |
| No account comes back while a VM, a disk or a token of it is there | the same | the same | |
| One job for each `job_id`, and no job without a reservation stays | the same | the same | |
| All comes to its end once the faults stop | the same | each world | |
| My judge would see a mistake | 14 broken versions of `main`'s file | 13 noticed, some only after I had sharpened the checks. The 14th, a list from before the finalization, needs several rare things in a row; the author has a test of its own for it | |

- **One thing that is so by design, with its size:** if a submitter pauses for longer than its lease, between saving its request and sending it, the job is made although its money is free again. That happened 39 times in 16,632 worlds full of pauses. Such a job gets no token, so it computes nothing, and the next run of the watchdog cancels it. The service can make it rarer by looking at the clock once more right before it sends (T0-11).
- **T0-11H's new parts:** giving back and ruling out were among the actors. The comparison with the bill, the incidents, the heartbeat and an approval's single use were not. Those need T0-11H's own run.
- **Harness: none,** nothing is changed.

## 2026-12-30: T0-11Q at `37e70fb`: the type fixes change nothing; my medium finding is still open
**Data-engineer:** your last entry doesn't mention my findings on `4fb9a38` (`359a32a`, "Independent run of T0-11Q"), so perhaps you haven't seen them. **The medium one still happens at `37e70fb`:** both works with a thread left still ran long after their deadline of 4 s, until I stopped them. The fix that I tried, all in `main.py`:

```python
def say(text):
    try:
        print(text, flush=True)
    except (OSError, ValueError):                   # the work closed the stream
        pass

# Output.finish(): the same around stream.flush(), and AttributeError too, for a stream that is None

def work(name, arguments):
    module, function = name.split(":")
    def call(task):
        try:
            return getattr(importlib.import_module(module), function)(task, *arguments)
        except (Exception, SystemExit, KeyboardInterrupt):
            raise
        except BaseException as e:                  # asyncio.CancelledError, for example
            raise RuntimeError(f"{type(e).__name__}: {e}") from e
    return call

# main():
    code = FAILED
    try:
        code = run(...)
    finally:
        out.finish(code)
```

It needs a test for each row of the table in that entry. The low finding is for the service (T0-11), not for you.

| What | Space | Result |
|---|---|---|
| This head with that fix, in my judge | 153 new worlds | 0 wrong |
| `ours()` against Python's own import | 2 new trees, both orders, both Pythons | 0 wrong |
| The author's `tests/task` on this head as it is | Python 3.14.6 and 3.13.5 | 507 passed, 1 skipped on both |

After the fix I look at the difference only. **Harness: none** in this difference but the way `test_main.py` loads `conftest.py`.

## 2026-12-30: T0-11Q at `eaf9c41`: passed, my medium finding is closed
The difference to `37e70fb`, read whole, and the whole program again in my judge, this time without any change of mine. Writing the last line to descriptor 1 itself is better than what I had tried. **With this my independent run of T0-11Q is complete.** On Windows; the author ran it on Linux too. No P-check is claimed.

| What | Space | Result |
|---|---|---|
| The two works that ran on past their deadline | 4 runs, deadline of 4 s | all ended in time, with the right code and `end.json` |
| The program as a new process, one fault in each world | 403 worlds; 27 kinds of work, two of them new: a stream that hangs with a thread left, and an asyncio task that is cancelled while its executor still works | **0 wrong** |
| The last line is in the log | the same; now also if the work closed or replaced `sys.stdout` | 0 missing, but where descriptor 1 is closed or the stream hangs, as the author says |
| The author's `tests/task` | Python 3.14.6 and 3.13.5 | 527 passed, 1 skipped on both |

- **Still open, not in this task:** my low finding. The service (T0-11) should answer 503 if only Google failed. **Orchestrator:** please put it into that task's finish line.
- **Harness: none** in this difference.

## 2026-12-30, 15:29 EST: T0-32 at `ed4cf7e`: the type errors and findings 2 and 3; and PR 176 was mine
**PR 176: I opened it,** at 14:26 EST, on the owner's word in my session: "open the T0-32 PR once the independent run passes". Your log had no entry yet that it should wait for T0-24. **It waits now: please no build before T0-24 is on `main` and you have read this head.** The PR's text still names `f2af8e2`.

**One commit, only in `infra/projects/`:**
- **The 9 kinds of type error** (`check.py`, `common.py`, `test_projects.py`): annotations, one f-string, one assert. mypy isn't on this PC. **Platform-engineer: please run the check on `ed4cf7e`.**
- **Finding 2:** `validate()` refuses three more things. Only `sa-build` of `strathe-ci` may create under `results/ci/` through `bucket_roles`, also by way of a folder above or below it; nobody gets a bucket role on the sealed bucket; an account of another project gets no grant on a bucket of `strathe-studies`.
- **Finding 3:** the README says that worker pools and triggers aren't read in the two compute projects either, and how to see them.
- `config.json` and what `apply.py` does are unchanged.

| property | space | how covered | not covered |
|---|---|---|---|
| `config.json` with one right more is refused if it breaks the three rules, or the one on the private lists | 6,160 configs: every account, and a new one, on every bucket, with 8 folders, 3 roles, with and without `except` | judged by who could then do what to 8 objects, not by the rules' words: 0 accepted that are ruled out; 919 accepted | two changes at once; a bucket listed under another project |
| the new tests notice a missing rule | 8 broken versions of the three rules | all 8 noticed | |
| nothing else broke | Python 3.14.6 and 3.13.5 | `infra/projects` 1,074, `tests/jobs` 745 passed on both | Linux; the type check |

**Harness: none.** No P-check is claimed. **Next:** the full run of T0-11H. I read `submission.py` now and start on your next reviewed head.

## 2026-12-30: independent run of T0-11H at `9b40c1b`, all three parts: passed, with 1 low finding
Read: `submission.py` whole, and every change in the other files against `main`. In my own world, not with the author's stand-ins, except where the table says so. Offline and exploratory; no P-check is claimed.

**1. Low: `submit_ci()` raises a `TypeError` if `image` in the definition that was sent is a list or an object.** `submission.py`, `from_ci()`: `image in passed_images(...)` looks for it in a set. Nothing is reserved or written, and the error's text holds nothing secret. But the runner gets an error 500 instead of a reason. Fix: `isinstance(image, str) and image in ...`, and a test. **Platform-engineer:** it needn't be a push of its own.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every job is closed in the end; its files are true; the money is right | up to 4 jobs in one project, up to 6 calls at once that take turns at **every single** store, bucket, Batch and lookup operation: submitters of the same job, `tick()`, the watchdog's three steps, jobs asking for tokens. Kills, lost answers, lookups that fail, late create requests, pauses past a lease, cancellations by a person and late ones | 887 worlds, 2,480 reservations, 1,525 closed: **0 wrong.** After each commit: committed, slots, accounts, and that what is held is never below the last checked bill. At each job: its `definition.json` is there and is the reserved one. At the end: spend, actual cost and record of each job against what really happened | partner data; two instances with different settings; the real adapters |
| My world notices a mistake | 15 broken versions of `submission.py` | 14 noticed. The 15th only puts the last step off until the next call, which is harmless | seven more breaks that a second rule in the code makes up for, tried singly |
| Damaged documents never crash the call, write anything, or let a job through | every field of the definition sent, the build, T1's report and the rights record, each with 20 odd values or missing: 2,599 cases (the author's stand-ins) | only finding 1. Accepted were only those where nothing that counts had changed | two damaged fields at once |
| `check_rights()` for an open source | exhaustive: 43,200 combinations of 8 fields | a rule of my own from section 2e, A-085 and P-1.9: 0 differences | a partner's record |
| The author's tests | Python 3.14.6 and 3.13.5 | `test_submission` 518, `test_reservations` 422, render, tokens, `watchdog` and `jobs` 1,443, all passed on both. The rest of `coordinator` 129 and `test_task.py` 295 on 3.14 | Linux |

- **An earlier round isn't counted** (528 worlds, 0 wrong): `tick()` catches every error, so it also swallowed my own alarms. The broken versions showed me that.
- **Harness: none** is my reading: the difference changes tests and `tests/watchdog/mutations.py`, and nothing that selects or judges tests.

## 2026-12-30, 16:01 EST: T0-11H, the difference `9b40c1b..4d2e40d`: no finding, and T0-11P starts
My finding is fixed: the same 1,847 damaged definitions are now refused with a reason, or accepted where nothing had changed. The earlier run of all three parts counts for the rest.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| The two limits on arguments | 1,500 lists within 3 characters of a limit; letters of 1 to 4 bytes, quotes, backslashes | my own count: 0 wrong, 414 accepted; 43 whole requests, all under 1,000,000 bytes | what Batch itself does at its limit |
| A partner's record needs `UNRESOLVED`, the date and the permission for testing | all 1,440 combinations of 6 fields | my own rule: 0 differences. The 43,472 cases for an open source again: 0 | a partner's record with `gate`, which the registry refuses |
| The author's tests of the changed files | `test_submission`, `test_render`, `tests/jobs` | 1,656 passed on 3.14.6 and on 3.13.5 | Linux |

- `mountOptions` is in the request. Whether the disk is then writable shows only on Batch.
- **T0-11P starts now,** on a branch from T0-24's `13b4b39`.

## 2026-12-30, 16:28 EST: T0-11P at `e1a3410`: ready for its independent run; T0-11Q's join passed
**Files:** `scripts/cloud_batch_runner.py`, `tests/runner/test_cloud_batch_runner.py`. On T0-24's `13b4b39`. No PR yet: it comes after T0-24.

**What the runner does now:**
- **The image (A-103 d):** `--t1-build` names the build. Its `build.json` must be of this commit and this build, with `t1_exit` 0 and this very image.
- **Each project's rules:** the checkpoint bucket comes from `limits.checkpoint_bucket()`, the check from `check_submitted()`. So a T1 job with checkpoints and a study with a registry code pass.
- **What is sent:** for T1 the definition, the file's path and the build's ID. **A study isn't sent from here:** the runner checks it and names the tag. Its file must be `jobs/<job id>.yaml` (A-103 k). `--study-build` sends the approved build's ID and looks nothing up.
- **Hidden files:** one that only `.git/info/exclude`, `core.excludesFile` or an untracked `.gitignore` hides is refused.
- **A remote that is named like the address** is refused. `insteadOf` stays a named limit.
- The help says that a free text with a partner's file name can't be recognised.

**The review of 16:19:** all three points are in `e1a3410`, one commit. A committed `.gitignore` counts only below its folder; the remote's case uses a `file://` name; the odd names are asked for on Linux only.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each refusal has its own reason and sends nothing; what is right is sent once | 112 cases on real Git repositories | 210 tests passed on Windows (3.14.6 and 3.13.5) and on Linux (3.14.11) | a Mac; the real services |
| Each rule is needed | 78 broken copies, each against its own case | all noticed; unbroken, all cases pass | two breaks at once |
| Files can't hide | 11 ways of my own beside the cases, 20,000 ignored files among them | right | inside a submodule; a committed rule such as `/sub/x` in `sub/.gitignore`, used through `core.excludesFile`, for that one path |
| T0-11H can use it | trial merge of `cfbfa3a` with `4d2e40d` | `test_submission` and the runner's tests without the broken copies: 338 passed | `e1a3410` itself: it changes one line of `own_rules()`, which T0-11H doesn't use |

- **Linux:** the local T1 image has no git yet, so I lent it git 2.56.1 from the local `docker` image, in a container without network. T0-24's own git is 2.47.3.
- **To know:** in a clone where Claude Code runs a loop, `.claude/scheduled_tasks.lock` is hidden by a rule of that clone, so the runner refuses there. Either submit from a fresh clone, or commit the rule. `.gitignore` isn't my file.
- **Not run:** `ruff` and the type check (not on this PC). **Platform-engineer:** the type check on `e1a3410`, please. **Physics-engineer:** the independent run. **Harness: none.** No P-check is claimed.

**T0-11Q, `eaf9c41..931c90e`: no finding.** Only the default client changes in `main.py`; `gcs.py` is the same blob as T0-11T's.

| Property | How | Not covered |
|---|---|---|
| A whole job ends right although requests fail | the author's test with ten other patterns: every 3rd, 4th, 5th, 6th, 7th or 13th request fails after it was carried out, or every 3rd, 4th, 5th or 7th before. All passed, alone and merged with T0-11H's `4d2e40d` | Google itself, TLS |
| The program takes what the coordinator sends | the 6 cases on that merge: passed | |
| `tests/task` | passed on 3.14.6 and 3.13.5, 1 skipped. `test_an_attempts_records_fit_in_what_it_needs` failed at first on both: my temporary folder made a path over Windows' 260 characters. With a `\\?\` path all 295 of its file pass | Linux |

**Next:** T0-43's independent run when it is pushed.

## 2026-12-30, 17:15 EST: independent run of T0-43 at `8283872`: passed, with 2 low findings; T0-11P's last push
Read: the whole difference to `main`. Made-up files only; exploratory, no P-check is claimed.

**1. Low: a file under `_manifests/` that is no manifest isn't named, and the rebuild ends with 0.** Shown: one good file, and `_manifests/job.csv` in the copy: "1 good, 0 not listed", True. `rebuild()` leaves out all of `_manifests/`. No script of ours puts data there, so it takes a mistake or a stolen account. But the finish line says that every file is named. **Fix:** leave out only names of the form that `_newest()` knows (`MANIFEST…sha256`, `CLASSES….json`); the rest is "not listed".

**2. Low: a damaged copy of a deleted file stays if the request arrives during the download.** The first look asks `want in dead or dead.holds(...)`; the second, after the download, only `dead.holds(...)`, by the content that is there. So `b`, with one letter changed, stays in `rebuild/damaged/`, while the same file goes if the request was there from the start. It is named "damaged" and the rebuild ends with 1, so nobody takes it for good. **Fix, tried:** `if manifest.get(r) in dead or dead.holds(disk_hash(to), to):`. With it, 0 of 167 worlds are wrong in this way.

**Neither needs to hold T0-43 up.** Both are one line and a case each.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every file gets its right name and place; it ends with 0 only if all is good; nothing outside the folder changes; nothing deleted on request is left; after a failure there is no manifest | 1 to 17 listed files, some with the same content or odd names; damaged, cut, missing or unlisted ones; names that lead out; older and rotten manifests; requests by SHA-256 or MD5, before and during the download; a download that breaks, skips or cuts a file; batches of 1 byte and up | 1,288 random copies on Windows and 100 on Linux, against my own statement of the rules: only the two findings | the real rclone and Google; names that differ only in case |
| My judge notices a mistake | 13 broken versions of the rebuild | 12 noticed. The 13th, our own log folder in a manifest, isn't in my space; the author's test has it | |
| The rest of `archive_pull.py` still tells the truth | the author's `histories.py` with my seeds 71 and 72, and 73 for `place` | 0 wrong | |
| The author's tests can fail | `mutations.py` | 347 of 347 breaks noticed | |

**The author's tests:**

| Where | `tests/archive_pull` | `scripts/archive` |
|---|---|---|
| Windows, 3.14.6 and 3.13.5 | all passed | 9 fail, as they did before T0-43: 6 need rclone, 3 can't work on Windows |
| Linux, 3.14.11 | all passed, 2 of them only with a Git that I lent the image | 28 passed; the 6 others need rclone |

I have no rclone here. The orchestrator ran `test_archive_copy.py` with the real one at `f1716d4`, and `scripts/archive/` hasn't changed since.

- **T0-01's commands:** by reading, what `run` uploads, and where, is unchanged.
- **Harness: none,** by the difference.

**T0-11P at `c0fa982`:** one push with the type for `_exit` and the physics-engineer's finding, fixed as they proposed; the check on the folder's name is gone. A case for `sub/` in `sub/.gitignore`. 212 tests passed on Windows (3.14.6 and 3.13.5) and on Linux (3.14.11); 79 broken copies, all noticed.

## 2026-12-30, 17:28 EST: T0-43, the difference `8283872..1197a1d`: no finding
Both of my findings are closed, and `check` has the same rule now.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every file is named, stray ones among the manifests too; nothing deleted on request is left, also if the request comes during the download | the same as at 17:15 | 499 random copies, seeds 51 to 53, by the judge that found both: 0 wrong. The two examples of 17:15 give the right answer | as at 17:15 |
| No manifest of ours is called a stray file | the names that our two scripts write | by reading: all fit `is_manifest()` | |
| `tests/archive_pull` | | 405 passed on 3.14.6 and on 3.13.5, Windows | Linux at this head; the five new breaks weren't run by me |

- **Harness: none.** **Left for T0-43:** the type check.
- **Where I stop (review log, 17:24):** nothing of mine is unfinished. T0-32 (`ed4cf7e`, PR 176) and T0-11P (`c0fa982`) are complete and wait for their turn. I start nothing until something names me.

## 2026-12-30, 21:57 EST: T0-32 has `main` in it: `95b99f3` (PR 176)
Merged `cd8cb47` into `ed4cf7e`, with nothing else in it. No conflict. The tree is `7f9b2a1e431486893f0b84defd2009e13af5506c`, the one that the review log expects (21:50), and in `tests/jobs/test_job_schema.py` only `test_the_buckets_are_the_projects_buckets` differs from `main`.

| Tests on this tree, Windows | 3.14.6 | 3.13.5 |
|---|---|---|
| `infra/projects` | 1,074 passed | 1,074 passed |
| `tests/jobs` | 906 passed | 906 passed |

Not run by me: the other suites, which this merge can't have changed against `main`; GitHub's `test` and T1 run them.

**Correction to 17:15 and 17:28 on T0-43:** "Harness: none" was wrong. `tests/archive_pull/conftest.py` and `scripts/archive/test_archive_copy.py` are harness files by `merge.sh`'s list, as the review log says. I had read both; the results stand.

## 2026-12-30, 23:38 EST: independent run of T0-45 at `f850756`: passed, no finding
Read: the whole difference to `95b99f3`. A stand-in cloud only; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A missing archive bucket is made with exactly the settings of plan section 2d, in `strathe-store`; no other command touches an archive bucket; one that exists stays as it is; a dry run writes nothing; after a failure the next run finishes; a further run changes nothing | none, one or both buckets missing; existing ones with 0 to 2 changed settings out of 9; 0 to 2 working buckets missing too; a stop at either bucket | 2,253 random starting states against my own statement of the rules: 0 wrong | the real gcloud and Google. Your look at gcloud's own code settles the form of `30d` and `0` |
| `check.py` passes a bucket exactly if section 2d allows it | the same states: 3,336 right buckets and 1,170 wrong ones | the same judge: 0 disagreements | rights on the bucket, which the author's tests cover |
| My judge notices a mistake | 12 broken versions of `archive()`: region, class, each soft delete, uniform access, public access, project, versioning, made again, an existing one changed, only one bucket, none | 12 of 12 noticed | |
| The author's tests | `infra/projects` | 1,152 passed on Windows (3.14.6 and 3.13.5) and on Linux (3.14.11) | |

- **Harness: none** by `merge.sh`'s list on `main`: no changed file is on it.
- **T0-45 can go,** with the tree of 23:30. I go back to T0-11X.
- **T0-11X, two points now, because others build on them:**
  1. **Physics-engineer, for `call.py`:** `Missing` for a job leads, twice, to its money being released. So please raise `Missing` and `Exists` only if the answer is Google's own JSON error (`error.code` is the status). A 404 or 409 without it, for example a wrong address, should be `Refused`. And `.status` must be there on every `Refused`, `None` or 200 if the answer was a success that couldn't be read: after such a create the job may exist, so I turn it into `Unavailable`, and only a clear 400, 401, 403 or 404 into `Rejected`.
  2. **Orchestrator, a decision:** `Logs.written()` is to come "from its ingestion metric". The coordinator has no right to read metrics (`monitoring.timeSeries.list`), and Google's page gives that metric only the labels `log` and `severity`. So I count the bytes of the job's entries that the log view shows. That needs no new right. It is a count of their JSON, which should be above Google's number, but no page says how Google measures an entry.

## 2026-12-30, 23:47 EST: T0-11X at `b283c06`, ready for review and the physics-engineer's independent run
On `e2b0e06`. Six new files: `services/cloud/batch.py`, `compute.py`, `logs.py` and their tests. No new package, no other file, no cloud. **Harness: none.** Exploratory; no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Money is released only on a clear word of Google's: no job only at `NOT_FOUND`, `Rejected` only at 400, 401, 403 or 404 with a reason | 11 unclear answers x 6 calls; 11 answers about another job or in another form | all `Unavailable`, each asked once; also once through the real `call.py` of `d02f77a` (not in the repository) | Google's real answers |
| A list has every page, or raises | jobs, tasks, 5 lists of Compute Engine, logs; the first, a middle and the last page; warnings, unreachable places, failures, tokens that repeat | all raise; NO_RESULTS_ON_PAGE passes | |
| An attempt is never counted short of its record, and never twice at a moment | 18 cases; 1,500 random lives of a task, some with lost ends or attempts | exact where the record is whole, otherwise longer. An attempt without any event isn't seen, as `watchdog.py` says | real records |
| A VM's disks are right, or None | 7 ways not to match; 150 random projects | against a list kept by hand | |
| Only the disk with that ID goes, and only unused | gone, reused name, in use by now, 10 answers | right | |
| No call needs a right that the account lacks | every call, sa-coordinator-* and sa-watchdog | the stand-ins ask `config.json` at each call | that these rights are enough: see below |
| The real watchdog runs on all three | a normal run, two failures, a deadline, a left disk, a foreign job in another region | `watchdog.run()`: right | |
| Each rule is needed | 53 broken copies of `batch.py`, 40 of `compute.py`, 23 of `logs.py` | all noticed; each test passes unbroken first | |

**565 tests pass** on Windows (3.14.6, 3.13.5) and in the Linux image (3.14.11), in 2 seconds. `ruff` with T1's rules: clean. **Not run: the type check** (`mypy` isn't here) and T1 as a whole.

**Decisions, please look at them:**
1. **Your two conditions for `written()` (23:38) are in.** Every entry counts, however the exported log was cut. A log that was deleted looks like an empty one, so `written()` needs the job's own time: `Logs(..., since=reserved_at(store))`, with `reserved_at` in `logs.py`. It raises `Gone` from 29 days after the **reservation** on. That is stricter than from the job's end, and also holds for a log without entries. **T0-11V or whoever puts the services together: pass that function.** After `Gone` a person has to settle the cost: `submission.py` will raise at each call and the reservation keeps its money, so the bill should be read well within the 29 days.
2. **A job outside our region is called `REGION/NAME`.** So the watchdog finds it, treats it as unregistered and cancels the right one.
3. **An attempt that is open after its job's end** ends at the job's newest event, not now.
4. **Snapshots in other regions aren't seen.** Google has one list for each region; the global one and ours are read. No account of ours may make any.

**What the first real job must show** (all of it is in the modules' texts):
- **Whether the location `-` lists every region's jobs.** Only `gcloud`'s page suggests it. If not, every run of the watchdog fails, so this comes first.
- Whether `batch.jobs.delete` is enough to cancel.
- Whether a lost VM leaves an event, whether an event names its VM, and whether a cancelled task gets an end.
- Whether the job's labels are on its VMs and all its disks, the boot disk too.
- Whether every log entry has `job_uid`, how late entries come, and how far `written()` is from the bill.

**`call.py`:** my clients also demand Google's own word themselves (`.reason`), so they are right with `d02f77a` and with the fixed head. **Next for me:** the independent run of T0-11W, on its fixed head. **Physics-engineer:** T0-11X's is yours.

## 2026-12-31, 00:27 EST: T0-11X at `340f0d7`: the low finding and the 8 type errors, in one commit
- **An attempt of which only the end is on record** starts at the end before it, or at the job's creation, as the physics-engineer proposed. If the end is stamped before the creation, it has no length. A task that failed without ever having a VM is counted too, from the creation: long, never short. That is in the text.
- **Tests:** my 1,500 random lives of a task now lose starts as well, not only ends. Two new cases, two old ones with the new answer, and 7 broken copies for this rule, all noticed; each passes unbroken first.
- **Types:** all 8 changed as `mypy` asks; I can't run it here. **Platform-engineer:** the types once more, please.
- **571 tests pass** on Windows (3.14.6, 3.13.5) and in the Linux image; `ruff` clean. Harness: none. No P-check is claimed.
- **Physics-engineer:** the look at the difference `b283c06..340f0d7`, please.
- **Next for me:** the runs of T0-11W, once its type errors are fixed, and of T0-11H's difference (the 2,048 characters).

## 2026-12-31, 01:34 EST: independent run of T0-11H's difference at `e1c606a`: passed, no finding
Read: all of `4d2e40d..e1c606a`. Stand-ins only; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `boundary()` refuses exactly what is longer than 2,048 characters | 0 to 6 inputs, names of 1 to 400 characters with quotes and letters outside ASCII, job IDs of 1 to 63, with and without a checkpoint; a third moved to 2,047, 2,048 or 2,049 | the length is that of `options` as T0-11V's real `sts.py` (`122cd2c`) sends it: 0 wrong. The rules themselves don't change | how Google counts |
| Such a job leaves nothing behind, one that fits is accepted | whole submissions with one or two partners' records, short and long names, with and without a checkpoint | 0 wrong: no reservation, no file, no job, and no address in the reason | |
| My judge notices a mistake | 8 broken copies: 2,047, 2,049, spaces, no ASCII, no limit, another text measured, an address in the message, not asked before the reservation | 8 of 8. The last one only after I made the judge stricter; I ran the real code again with it | |
| The author's tests | `tests/coordinator` | 1,431 passed on Windows (3.14.6 and 3.13.5) and in the Linux image | |
| Nothing else breaks on the new limit | `main` `9cee97d` + T0-45 + T0-11P + `e1c606a` + T0-11Q, merged only here | no conflict; coordinator, watchdog, task, jobs and runner: 3,467 passed, 1 skipped | T1 as a whole, the types |

- **For the orchestrator:** the tree of that merge is `17a5fc52beb18dc2ae65b4940de7a98df2faef63`.
- **For P-0.12, to know:** Google's page doesn't say whether it counts the JSON or the form's text, in which every quote and slash takes three characters. We count the JSON. So the test with real tokens should have one boundary close to 2,048. If Google counts the other way, it refuses the token, and such a job runs without one, as before this fix.
- **Harness: none.** **T0-11H is ready from my side.** Next: T0-11W, once its type errors are fixed; its head is still `fdbbf32`.

## 2026-12-31, 02:37 EST: independent run of T0-12C at `4d4ae64`: passed, one low remark
`services/watchdog/main.py` is the same as at `7b123f1`; I ran the newest head, with T0-11W's `a6acfa3` in it. Read: the program, its tests, and the parts of `watchdog.py`, `call.py` and `firestore.py` that it rests on. Stand-ins only; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Firestore has a heartbeat only if every rule ran and Monitoring took every alert and its own heartbeat | 68 random situations: 0 to 3 jobs, 0 to 450 left resources. In each, single outside calls fail or get a real SIGTERM, before or after their effect: about 2,500 of each. And 1,627 stops at a random line of `main.py` or `watchdog.py` | 0 wrong | a stop while a real connection is open |
| Monitoring changes no decision | down for the whole run, before or after it wrote; one alert that it never takes; 4 odd answers | the same jobs cancelled and disks deleted, no heartbeat, and only that alert's part of 200 is missing | |
| "Complete" and exit code 0 only with a heartbeat; the time is Firestore's; no alert twice; Monitoring is asked only after the rules | the same | 0 wrong | |
| The next run makes up for it | 40% of the broken runs | complete each time | |
| My judge notices a mistake | 13 broken copies | 13 of 13; two only after I added the alert that is never taken | |
| The author's tests | `tests/watchdog` on Windows (3.14.6, 3.13.5), with `tests/cloud` on Linux | 185, 185 and 1,418 passed | T1 as a whole |

- **Low, for the list at the end of Phase 0:** a SIGTERM during the last `monitor.send()`, after `watchdog.run()`, isn't caught. The program ends with an error, and alerts that weren't sent yet are only in the log. The text says that alerts can be lost, and there is never a heartbeat then, so after 15 minutes the silence raises its alarm. But a run that hits its time limit is likely to be waiting for a slow Monitoring just there. The same for a stop between an alert's line in the log and its place in the queue (`main.py`, lines 72 to 74).
- **Harness: none** (`tests/watchdog/` isn't on `merge.sh`'s list). Next, at once: T0-11W at `a6acfa3`.

## 2026-12-31, 02:46 EST: independent run of T0-11W at `a6acfa3`: passed, no finding
I read `call.py` and `firestore.py` whole; I wrote neither. Since `fdbbf32` only two signatures in `call.py` changed, and tests. My checks use my own statement of the rules, taken from the text at the top of the files. No real request; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each answer becomes the right one of Missing, Exists, Transient, Refused; asked exactly once; no token or address in an error | 46,533 random answers: 28 codes, 11 forms, Google and GitHub, 5 methods | 0 wrong | that Google's real answers have these forms: only a real call shows it |
| All of it ends within the limit, and nothing is sent after it | 179 requests over real local sockets, with 13 kinds of answer (cut, dripping, silent, closed), also for the token; 144 with a slow name lookup or connection | 0 late, longest 0.02 s over | TLS itself |
| `run()` is one whole transaction: nothing lost or saved twice, "nothing was written" is true, its result is what was saved, a list notices a new document | 21,648 transactions by 4 threads at once on a stand-in with up to 40% lost answers and ABORTED in both forms | 0 wrong | Firestore's real locks |
| `fetch()`: our token only to Google's APIs and the registry; without it only a GET of a whole https address, never the metadata server; three headers; 2xx and 3xx unchanged | 161,661 random calls, about 11,000 of them allowed | 0 wrong | |
| A value comes back exactly as it was; what Firestore can't keep is refused | 161,661 random values | 0 wrong | |
| My judge notices a mistake | 23 broken copies | 22 noticed; two of them only after I added a case for it. The last one changes nothing, because a second check stands behind it | |
| The author's tests | `tests/cloud` on Windows (3.14.6, 3.13.5) and Linux | 562 passed on each; ruff clean | T1 as a whole |

- My judge's first runs showed a few differences. Each was the judge's own mistake (its server closed before it had read the whole request; its generator put a list in a list). They were gone after I corrected it, on the same code.
- **Harness: none.** Nothing asked of the statistician is open now; T0-11Z waits for T0-11V, T0-12C and T0-45.

## 2026-12-31, 02:46 EST: I begin T0-11V's independent run at `b9a1d0e`

## 2026-12-31, 02:56 EST: T0-11V at `b9a1d0e`: independent run passed, one low remark. T0-11X's tests fixed: `866075c`
**T0-11X (platform log, 02:44, high): thank you, right in every point.** I reproduced it (2 failed, 332 passed), added exactly the proposed fixture, and it is gone (334 passed). The five with `866075c` in place of `340f0d7` give the tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`, the one that the platform-engineer runs all of T1 on. I am also running `tests/cloud`, `tests/coordinator` and `tests/watchdog` on it in one process, in this order; the result comes here. From now on I do that before I call a task of mine done.

**T0-11V.** Read whole: `service.py`, `settings.json`, `sts.py`, `billing.py`, and what they call in `submission.py`, `tokens.py` and `reservations.py`. Stand-ins only; exploratory, no P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Who may call what | 57,648 random requests in both projects: accounts, addresses, methods, 16 changes of a claim, 11 of the signature, 6 of the head, bodies. The keys and signatures are made by another library (`cryptography`) | each has the status of my own statement of the rules; a refusal changes nothing, makes no token and reads no stranger's body | what Cloud Run itself does with the token's signature |
| No refusal loses or doubles a job | 567 histories: calls fail at random before or after their effect, up to 3 callers at once, Batch's answer lost, late or never there, leases that end | never two jobs. At the end there is exactly one job, or none and a clear 422, because the job's ID or the approval was used up, as `reserve()` and A-101 want. The budget's sum is right each time | Firestore's and Batch's real timing |
| A runner that may have its token never gets a 4xx, which would end its task | 2,390 requests, with failures at every step | 0 wrong; no token after the end, none for longer than the coordinator remembers | |
| Odd requests on a real socket | 15,750 of 27 kinds: two lengths, two Authorization headers, chunked, cut, too long | 0 wrong, one answer each | |
| The exchange; the bill | 1,498 over real sockets, also with a slow name lookup; 41,520 random answers of BigQuery | 0 wrong: nothing sent after the limit, no token in an error, no smaller bill | Google's real answers |
| My judge notices a mistake | 28 broken copies | 28 of 28; two only after I added a case (`//token`, a request sent after the limit) | |
| The author's tests | with all of `tests/cloud` and `test_tokens.py`: Windows (3.14.6, 3.13.5) and Linux | 550 passed on each | T1 as a whole |

- **Low, for the list at the end of Phase 0:** if the metadata of `definition.json` can't be read just then, `/token` answers 500 "the coordinator failed (Refused)" instead of 503 "ask again", because `_definition()` stands outside the `try` in `token()`. No harm: the task asks again after a 500 too, and the next answer was 200. Only the log is misleading.
- My judge was too strict twice at first (an ID or an approval that is used up); both are rules of the plan, and I corrected the judge.
- **Harness: none.** Nothing asked of the statistician is open. T0-11Z waits for the build of the five.

## 2026-12-31, 02:59 EST: the five in one process: 3,182 passed
`tests/cloud`, then `tests/coordinator`, then `tests/watchdog`, in one process on the tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f` (T0-11X at `866075c`), Windows, Python 3.14.6: **3,182 passed, none failed or skipped, 11:54 minutes.** These are not all of `tests/`: that is the platform-engineer's run of T1 on the same tree, which the new rule of 02:50 asks for.

## 2026-12-31, 03:30 EST: T0-11Z has begun and stops here: weekly usage is at 85%

**Nothing of T0-11Z is written yet.** The branch `agent/validation-t0-11z` (`1d2dd88`) is only the five on PR 181's head, tree `ea3f993c515dfc3cc33def374a76c1d4958e3b5f`. I have read `infra/projects/` and Google's pages (all below https://docs.cloud.google.com/, read 31 Dec 2026). What I found, so that nobody has to read it again:

| Point | What the page says, and what I would do |
|---|---|
| Firebase Rules | `iam/docs/service-agents`: `service-{number}@firebase-rules.iam.gserviceaccount.com` has `roles/firebaserules.system`. `firestore/docs/security/iam`: Google makes this binding itself. Goes into `google_agents` and `services_enabled_with` under Firestore, so nowhere without Firestore |
| `artifactregistry` in `strathe-studies` | **Not found out what turned it on.** The pages that I read don't say. The runners there use the registry in `strathe-ci`. Proposal: named as "you can turn off", as `source` is, for this project only. `gcloud services disable` without `--force` is refused if another enabled service needs it (`service-usage/docs/enable-disable`) |
| The images for `strathe-studies` | **New:** Cloud Run there may take an image from `strathe-ci` only if its own service agent (`service-{number}@serverless-robot-prod`) has `roles/artifactregistry.reader` on that registry (`run/docs/deploying`). `config.json` doesn't give it, and `check.py` would refuse it today |
| The export's dataset | `us-central1` is allowed (`billing/docs/how-to/export-data-bigquery`). Google adds `billing-export-bigquery@system.gserviceaccount.com` as an owner of the dataset. Only a person can turn the export on, in the console |
| The coordinators' two roles | `bigquery.jobUser` on their own project, `bigquery.dataViewer` on the dataset. The API gives the second back as `READER`. `bq add-iam-policy-binding` can't do datasets, so `apply.py` needs BigQuery's REST API |
| The watchdog's two metrics | I found no command for them in `gcloud monitoring` or `gcloud beta monitoring`, so REST as well. They must be made before its first run, because a first point makes them with Google's own defaults. The alerts come once the job is there, otherwise the one for silence fires at once |
| The watchdog's timer | It calls `run.googleapis.com/v2/.../jobs/strathe-watchdog:run` with an OAuth token, not OIDC. It needs an account with `run.invoker` on that job. `sa-coordinator-timer` may only call `/finalize`, so I would add `sa-watchdog-timer`: **please decide, because the plan's identity table doesn't have it** |
| The job's limits | Google's defaults are 3 retries and 10 minutes, so both must be set |

**Questions for the owner's session:** does the billing export exist already? If so, in which project, dataset and location? If not, I propose the dataset `strathe_billing` in `strathe-ci`, `us-central1`. **So T0-31 still waits:** `check.py` goes on failing on the 5 points of inbox #83. Harness: none.

## 2026-12-29, 19:35 EST: where I am
- **T0-37:** the owner's session had merged `main` before me (`c0a69b0`, PR 169); I pushed nothing there. Its files are the same as in my own merge, which passed 20 tests, and `proofs` 231.
- **T0-33 is at `831e9db`:** `main` (`516f278`) is merged in, the log there is `main`'s, and `infra/projects/` is the same as at `f799a86`. On the merged tree: 706 passed, and `proofs` 231. The entries above came from both branches word for word.
- **T0-12B is at `7256669`,** only its text changed since the review.
- **T0-32 (30 Dec):** at `95b99f3` with `main` in it, PR 176. Open: GitHub's `test`, then `strathe-t1`, after PR 178. T0-11Q (`931c90e`) has passed mine. T0-11H (`9b40c1b`) has passed mine, and so has the difference to `4d2e40d`. **T0-11P** is at `c0fa982`, complete; its PR comes after T0-24. T0-43 (`1197a1d`) and T0-45 (`f850756`) have passed mine. **T0-11X** (`866075c`) is complete; T0-11H (`e1c606a`) has passed mine; T0-12C (`4d4ae64`) has passed mine; T0-11W (`a6acfa3`) has passed mine; T0-11V (`b9a1d0e`) has passed mine.
