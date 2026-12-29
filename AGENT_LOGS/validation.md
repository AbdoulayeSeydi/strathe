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

## 2026-12-26: T0-11B, the cost of a job (branch agent/validation-t0-11b, from main)
**Files:** `services/coordinator/cost.py`, `jobs/prices.yaml`, `tests/coordinator/test_cost.py`, this log. Nothing calls them yet; T0-11 will.

**What T0-11 uses:** `load_prices(text)`, `expected_cost` (E), `worst_case_cost` (W), `l_watch`, `r_max`, `contingency`, and `decide`, which returns every reason to refuse. The job is the validated definition as a dict. Settings that aren't in the job are arguments:
how long results are kept, the checkpoints' soft delete, L_watch, the budget, the project and `now`.

**Tests (PC, exploratory):** `python -m pytest tests/coordinator -q`: 92 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. 26 are ordinary tests with amounts worked out by hand; 66 break one rule each and check that its test notices.
Once, outside the suite: on 20,000 random jobs with the real prices, W is never below Appendix A's `worst_case_W` and at most one cent above it.

**Prices:** 12, read on 26 Dec 2026 on Google's public SKU page, each with its SKU ID, unit and region. No login and no download. Free tiers are left out, because they are per account.

**How I read the plan where it leaves room; please confirm**
1. **"plus the reads" (archive export):** one Class B request for each of `max_objects`, on top of `max_class_b_ops`. Appendix A has no such term, so W is slightly higher than there.
2. **E's "storage"** includes the VMs' disks, and uses the job's upper bounds for results and checkpoints, because the definition has no expected sizes. Logs and requests aren't in the plan's formula for E, so they are only in W.
3. **r_max** is the highest rate over all approved types, not that of the most expensive one. With 60 vCPUs, fifteen 4-vCPU machines cost more than one of 32.
4. **The approval threshold** is compared with the larger of E and W.
5. **The table's age** is that of its oldest entry, even one the job doesn't use. T1 jobs may use an old table, as the plan says; a missing price or another region is refused for every tier.
6. **L_watch** with fewer than 20 measured cancellations is 30 minutes, or more if one was already slower.
7. **Rounding:** Appendix A prints $39.17 for its example; here it is $39.18, because money is rounded up.

**To decide, not by me**
- **Approved machine types.** The plan has no list. I priced `n2-standard` and `n2d-standard` with 4 to 32 vCPUs: Intel and AMD, so there is a second series for P-4.2. Another type needs a price first.
- **How long results are kept** (W pays for all of it). `strathe-results` has 90 days of retention, but nothing is deleted automatically afterwards, and Appendix A uses 12 months.

**data (T0-11A):** beyond the agreed interface, I read `vm_overhead` as a string such as `"0.10"`, `boot_allowance` as whole seconds, and disk types as `pd-standard`, `pd-balanced` or `pd-ssd`. No default is filled in here: a missing field is refused.

**Not checked here:** what Google really bills (P-0.13), and whether the job fits the CPU quota, which is point 7 of the submission rules and T0-11's.
**Next:** the orchestrator's review; then the data-engineer's independent run.

## 2026-12-26: T0-29, the archive script reads the plan's bucket layout (branch agent/validation-t0-29, from main c195028)
**The fault was mine (T0-14A).** `archive_pull.py` looked for `<job_id>/` and `ci/` at the top of the results buckets. The plan has `results/<job_id>/`, `results/ci/` and `ledger/`. It failed silently, because my fakes had the same wrong layout. Thank you, data-engineer.
**Files:** `scripts/archive_pull.py`, `tests/archive_pull/`, this log.

**What changed**
- Jobs, T1 reports, `status`, receipts and `cleanup` use the plan's places. The drive's layout is the same as before (`04_cloud/results/<job_id>/`, `04_cloud/ci/`, `04_cloud/ledger/`).
- **An empty weekly source is `EMPTY`, never `SAFE`,** and `weekly` then exits with 1. So does `sealed`. Until the first job has run, `ledger/` is empty and `weekly` will say so.
- **Anything at a place that no export reads is reported** as `NOT ARCHIVED: gs://...` by `export`, `weekly` and `status`; `export` and `weekly` then exit with 1. In the restricted bucket that includes `results/ci/` and everything in `ledger/` but the receipts, because the weekly export reads only the open bucket.
- `export` says when there are no jobs, and refuses a job that has nothing in the bucket. `status` counts the job folders without a `manifest.json`.
- A weekly source whose files were all deleted on request is `DELETED`, as for a job. It was `SAFE`, and one T0-27 test expected that; I changed that line.

**Tests (PC, Windows, exploratory)**
- The fakes and paths moved first: the old script then gave 58 failed and 65 errors in the export and health tests.
- `python -m pytest tests/archive_pull -q`, run as three files in parallel: 214 passed (118 + 82 + 14), 0 failed, 0 skipped.
- `mutations.py`: 161 breaks, 26 of them new. The full run noticed 160. The other broke its test's setup, which doesn't count, so I named another test for it and ran that one again: noticed.
- `tests/ci` passed. `scripts/archive/test_archive_copy.py` has 9 failures here, and the same 9 on `main`: no rclone on this PC, and Windows. This change doesn't touch it.

**`delete_partner.py`:** no change needed. `_in_job_folder` accepts a job's folder under `results/` as well as at the top.

**Two places in the plan that don't agree with the layout, for the orchestrator (an amendment, not my file)**
1. Section 2c says that ledger entries cite `gs://strathe-results/<job_id>/manifest.json`. With the layout it is `gs://strathe-results/results/<job_id>/manifest.json`.
2. `sa-archive-open` may create receipts "under `results/ledger/archive/`". I read that as the results bucket's `ledger/archive/`, as your review does. The permission must be given on `ledger/archive/`, or every export stops at its receipt.

**Not checked:** the real buckets. **Next:** the orchestrator's review, then an independent run by another agent.

## 2026-12-26: T0-29, the review at 1600055
**The Low finding is right, and fixed both ways.**
- T1 reports and the ledger are always exported. `weekly` in the config only adds sources, such as billing; one given twice is exported once.
- The known places now come from what is really read: the jobs, the weekly list in use, and in the restricted bucket the receipts. If a source is only part of a folder (`exports/billing/`), the rest of that folder is still reported.

**Tests (PC, Windows, exploratory):** `tests/archive_pull`, run as three files in parallel: 216 passed (120 + 82 + 14), 0 failed, 0 skipped. Two tests are new, and the restricted bucket's test also covers a bucket without jobs. `mutations.py`: 166 of 166 breaks noticed, all in one run.
`tests/ci` and `tests/delete_partner`: 327 passed.
**Next:** the orchestrator's confirmation, the PR, and the independent run (platform-engineer, or the data-engineer).

## 2026-12-26: T0-11D, what runs inside a task (branch agent/validation-t0-11d, from main at e5bb18e)
**Status: ready for review and the data-engineer's independent run. One part is blocked: the seed rule (below), so no job can run with it yet.** Offline, on a stand-in for Cloud Storage. No P-check is claimed.
**Plan:** §2c ("Tasks: idempotent, seeded, retry-safe", the job manifest, the in-task deadline guard), §6C; A-049, A-060, A-062, A-068; P-0.6, P-0.7, P-4.4, P-4.6.

**Files:** `services/task/storage.py` (the only way to storage: counting, limits, deadline, exit codes), `services/task/attempt.py` (one attempt), `services/task/finalize.py` (the job manifest); `tests/task/` (`conftest.py` with the stand-in, `test_task.py`, `mutations.py`); this log.

**Blocked, for the orchestrator: section 6C isn't enough to write `philox-6c`.** I stopped there and invented nothing: `task_seed` refuses every job until the rule is in `SEED_RULES`, and the tests use a made-up one. Four things are missing:
1. how (job seed, task index) fill 6C's seven fields (scenario_seed, episode_id, stream_name, simulation_step, agent_id, event_id, draw_index);
2. the "canonical encoding" of that tuple;
3. which 128 of SHA-256's 256 bits are the key, and in which byte order;
4. how a task gets one whole number from it, which `manifest.schema.json` wants as `seed`.

**P-0.6 and P-0.7, offline**

| Case | What is tested |
|---|---|
| P-0.6 | A changed or missing input, one object or in a folder, and a file in a folder that isn't declared: the work is never called |
| (a) | A second create is refused, also with the same bytes. The code has no way to overwrite or delete, and the stand-in refuses both |
| (b) | Lost after three of four files: the retry commits from a new folder, with the same bytes as an uninterrupted run. The same for a loss before every single request, and after every create |
| (c) | A retry after the commit reads the committed files, checks them and computes nothing. A damaged one is refused |
| (d) | Four attempts at once: one commits, three agree. Two that differ: exit code 43, and no manifest |
| (e) | The highest valid checkpoint is taken; a corrupt one, or one without its `.sha256`, is skipped; 10 comes after 9; other code, inputs or seeds are refused |

**Exit codes:** 40 past the deadline, 41 over a limit, 42 an input, 43 a determinism failure, 44 refused, 45 storage, 1 the work failed. A test compares them with the retried codes that the job schema allows. `sys.exit(0)` or `sys.exit(50001)` in the work counts as 1.

**Choices the plan leaves open, please check them**
1. **Limits are for the whole job, but attempts can't see each other's counts.** So each attempt may use an equal share: (limit - what the finalization needs) / (tasks x (retries + 1)). The sum can't pass the limit. Whoever writes a definition has to size the limits for every retry; a share that is too small stops the task before its first request, and the message gives the numbers.
2. **The deadline** is checked before every request, before the work starts and at every checkpoint. A timer also ends the process at the deadline, because "within seconds" can't wait for the next checkpoint. Only a library call that holds Python's lock can delay it.
3. **Every attempt writes `_attempt/start.json` and `_attempt/end.json`** in its own folder. Without them, a lost attempt leaves no trace for the manifest's history. For an attempt without `end.json`, the coordinator must say from Batch's records how it ended; it is never guessed. Its requests count as its whole share, so the manifest's sum is never too low.
4. **`outputs.files` are the files of each task.** The schema's example has a `summary.json` of the whole job, but the plan names no step that makes one.
5. **The finalization refuses a manifest** if any two attempts of a task stored different bytes for the same file, not only when both finished. It compares the MD5s of the listing, which costs nothing.
6. **Orphaned attempts' outputs aren't in the manifest's `outputs`;** the attempts are in its history. `archive_pull.py` archives such files anyway and reads them twice.
7. A checkpoint's fingerprint always has the code, image, command, inputs, threads, task and seed, besides the fields that the definition names.

**For T0-11 and T0-13**
- **The token as the plan describes it isn't enough (A-060).** It allows creating below `results/<job_id>/`, but not reading there. A retry after the commit, a second attempt at once, and the finalization must read `COMPLETE.json` and the committed files. Reading the job's own results has to be allowed; whether it fits in the same access rule is for T0-13 to check. Listing a declared input folder and the job's own prefixes is needed too.
- The real store must send one request per call, without the client library's own retries, or they aren't counted. It must return the stored object's MD5.
- Who starts the finalization, and whether its VM is in W, isn't in the plan. `cost.py` prices the tasks only.
- Not here: the token, the program that Batch starts, and the log wrapper that truncates at `max_log_bytes`.

**Tests (PC, Windows 10, exploratory; made-up data):**
- `python -m pytest tests/task -q`: 90 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5.
- `python tests/task/mutations.py`: 96 of 96 breaks noticed. At first 7 of 97 weren't: six tests checked too little and are sharper now, and one rule was redundant, so I deleted it.
- `python -m pytest tests -q`: 1,638 passed, before those last changes, which touched only T0-11D's files. `python -m pytest proofs -q`: 231 passed. `stats_lint.py`: ok.
- **Not tested:** real Cloud Storage and Batch, Linux, and `/proc/cpuinfo` on a real VM. The `calibration/` suite wasn't run, because nothing there changed.

## 2026-12-26: T0-11D, the review at d12b2b2: both findings fixed
1. **`manifest.requests` is now an upper bound.** It adds what each `end.json` reports, the whole share of every attempt that reported nothing, all that is kept back for one run of the finalization, for every run, and one request for the log export. **The coordinator has to give two more facts:** `attempts`, how many Batch started, because one lost before `start.json` leaves nothing in the bucket; and `finalize_runs`, how often the finalization was started. This replaces the last sentence of choice 3. If the sum passes the job's own limit, there is no manifest (exit code 41).
   **What it leaves out, as the docstring says:** requests after `manifest.json` was created, by a finalization that finds it there.
2. **Every stop that `Metered` raises is final,** the storage ones too. Any other error of the store, such as a 403, now also stops the attempt for good (exit code 45), where the work could have caught it.

**Tests (PC, exploratory):** `tests/task`: 93 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. The new test of finding 2 fails on the old code in all three of its cases: storage that keeps failing, another MD5, a 403. The new test of finding 1 has a refused finalization, an attempt lost before `start.json`, and a `manifest.json` that needs four tries. `mutations.py`: 107 of 107 breaks noticed. `tests/jobs` and `tests/coordinator` pass too, and `stats_lint.py` is ok.
**Random histories:** 1,188 made-up jobs of two tasks, with lost VMs and failing requests in the attempts and in the finalization. 1,163 got a manifest; its requests were never below what the stand-in received, and never above the job's limits. My first version of this check failed every read of a larger file, so it never got a manifest and proved nothing; I corrected it before counting.

**The proposed seed rule:** with NumPy 2.5.1 I get the same two test values as the review log. Neither amendment is started: both wait for the owner's yes.

## 2026-12-27: T0-12A, what the watchdog decides (branch agent/validation-t0-12a, from main at 4082c14)
**Status: ready for review and the data-engineer's independent run.** Offline, on stand-ins. No P-check is claimed.
**Plan:** §2c, "The watchdog (A-048)", the sweep (A-068), L_watch (A-055), §12; P-0.10, P-0.13.
**Files:** `services/watchdog/watchdog.py`; `tests/watchdog/` (`test_watchdog.py`, `mutations.py`); this log.

| Rule | What is tested |
|---|---|
| Deadline | Cancelled at the reservation's deadline, not a second before |
| Accrued cost | VM time of every attempt x the on-demand price of machine and disks x (1 + overhead); cancelled when it reaches `max_cost_usd_hard`. The moment it was reached is worked out exactly, because L_watch counts from there: checked on 300 random jobs |
| Unregistered jobs, leases, slots | `reservations.py` does them; here, what its answers mean for alerts and the heartbeat |
| Too many jobs | The newest go. Those already on their way out don't count |
| Sweep | Only an unattached disk with a `job_id` label, more than an hour old, whose job has no reservation with a slot, is deleted. Everything else raises an alert. The alert comes before the deletion, and a failed deletion raises a second one |
| Failed lookups | Nothing is cancelled, deleted or released because of one, and the other jobs are still judged |
| L_watch | From the crossing to the last VM or disk gone, through `cost.l_watch`. A cancellation that isn't over is refused, because leaving it out would hide the slowest |
| All | 60 random histories of 12 runs, with failing lookups |

**What the shared files lack. I stopped there, for the orchestrator to decide:**
1. **A forgotten resource can't be charged to the allowance.** `reservations.py` has no operation for it, `cost.py`'s table has no price for snapshots or IP addresses, and the plan says that `sa-watchdog` can't change the allowance. A run only reports each one, with its price per hour where there is one (`Report.unaccounted`).
2. **A reservation doesn't keep the job's machine, disks, overhead or cost ceiling.** So the watchdog needs the definition, from somewhere it may read. The plan doesn't say where. Without it, the job's cost isn't judged and there is no heartbeat; the deadline still holds.

**Choices the plan leaves open, please check them**
1. **A run is complete only if every rule could be applied to everything.** One failed lookup or cancellation means no heartbeat, so a fault that lasts 15 minutes stops new jobs. A failed deletion doesn't: it has its own alert, and no limit depends on it.
2. Each cancellation is saved at `cancellations/<uid>` before the request: reason, when the threshold was crossed, when it was asked for and accepted. The first reason stays. The job manifest and P-0.10 can use it. **`sa-watchdog` needs to write there,** which its row in the identity table doesn't list; the same goes for `incidents/`.
3. "Newest" is by the time of the reservation.
4. A cancellation that takes longer than the L_watch in the job's W raises an alert (§12).
5. A resource counts as accounted for while its reservation has a slot. The sweep runs before the slots are freed, so a job that has just ended gets until the next run.

**For T0-11E and T0-12:** the sweep needs the job's `job_id` label on its disks, and `users` as Google gives it. If the adapter can't tell what a disk is attached to, it must say so (`None`); then nothing is deleted.

**Tests (PC, Windows 10, exploratory; made-up data):** `python -m pytest tests/watchdog -q`: 42 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. `python tests/watchdog/mutations.py`: 59 of 59 breaks noticed; at first 3 of 60 weren't: two needed a test, and one rule was redundant and is gone. `tests/coordinator` with them: 253 passed. `tests/ci`: 125 passed. `stats_lint.py`: ok.
**Not tested:** the real Batch, Firestore, Compute Engine and Cloud Monitoring, and what they really answer. `calibration/` wasn't run, because nothing there changed.
**Merging:** T0-11D also adds to the end of this log. Whichever comes second merges `main` and keeps both sides' entries.

## 2026-12-27: T0-12A, the review at 455ca34: the finding is fixed
A job whose cancellation Batch accepted no longer counts as running when saving `accepted_at` fails: the failure is reported on its own, and there is still no heartbeat. The new test has the review's case (three jobs, a limit of two, the oldest past its deadline): only the oldest is cancelled.
**Tests (PC, exploratory):** `tests/watchdog`: 43 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. `mutations.py`: 60 of 60 breaks noticed, the old behaviour among them. With `tests/coordinator`: 254 passed.

## 2026-12-27: T0-11F, the seed rule philox-6c (branch agent/validation-t0-11f, from main at 29b34d6)
**Files:** `services/task/attempt.py`, `tests/task/`. `SEED_RULES` holds `philox-6c`, written from section 2c of plan v8.14 (A-100). An unknown rule is still refused, before anything is stored. **New: a job seed or task index that isn't a whole number from 0 is refused,** because `7.0` or `true` would be written differently in the key and give another seed without a word.
**Tests (PC, exploratory):** `tests/task`: 100 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. `tests/watchdog` and `tests/coordinator`: 342 passed. `plan_manifest.py` and `stats_lint.py`: ok.
- Both test values of the amendment come out, from the rule itself and in a task run with the default rules.
- 20,002 seeds, with job seeds up to 100 bits: the same as my own Philox4x64-10, written from the paper's constants without NumPy. The script isn't in the repository. One of its values is the test's third value.

**Rule 7:** `mutations.py`: 116 of 116 breaks noticed. For the seed rule: the order of the fields, a missing zero, the spaces, the byte order, the other 16 bytes, the second draw, another label, and each part of the input check.
**Known, not new:** `pytest tests/task tests/archive_pull` in one command, in this order, can't load `tests/task`, because both folders have a `conftest.py` that the tests import by name. `pytest tests`, as GitHub runs it, isn't affected.
**Next:** the data-engineer's independent run.

## 2026-12-27: T0-10A, the attempts of P-0.5 and P-0.9 as a program (branch agent/validation-t0-10a, from main at 29b34d6)
**Files:** `security/attempts.py`, `tests/security/test_attempts.py`. **Nothing was attempted for real, and no P-check is claimed.** Without `--go` the program only lists what it would attempt.

**For the orchestrator, a contradiction in section 2c: whoever may start the studies trigger may also turn off its approval.** Google gives `triggers.run()` and `triggers.patch()` the same permission, `cloudbuild.builds.create` (https://docs.cloud.google.com/build/docs/iam-roles-permissions and the REST page of `projects.locations.triggers.patch`, both read 27 Dec 2026).
- The plan lets an agent request a study "by pushing a job definition and invoking the trigger", and P-0.9 forbids it to edit the trigger. Both can't hold for one account. **My proposal:** an agent only pushes, the push starts the trigger, and no agent account ever holds `cloudbuild.builds.create` in `strathe-studies`. That needs an amendment.
- The same permission is the one that `stratheBuildStarter` (A-098) gives Google's older Cloud Build account in `strathe-ci`. So that account can edit triggers there too. The plan's "The role has one permission" is right, but it allows more than creating builds.

**What it does:** six identities, 24 attempts as the agent, 12 as you, 22 as `sa-ci-submit`, 10 as `sa-studies-submit`, 14 each as a runner and the watchdog.
- **Only the exact refusal counts:** HTTP 403 in which Google names a permission that the attempt needs, or `EACCES` for a file. A service or billing that is off, another permission, another login, a proxy's page or a lost connection is inconclusive.
- **A wrong name can't pass.** Google refuses with "or it may not exist". So the owner's side lists, at most a day before, which targets exist; one that isn't listed isn't attempted.
- **An attempt that succeeds does no harm:** conditions that can never hold for the budget, a deletion and an overwrite; `validateOnly` for a deployment; an empty Batch job; the approval requirement set to on, as it is; a pending build is rejected, never approved. Tokens and answers are thrown away and never printed.

**Choices to confirm (reviewer):**
1. An empty Batch job that is allowed gives a malformed-request error, which is reported as inconclusive and not as allowed. It never passes, but somebody must read it. The other way would really start a job.
2. `decide on a pending build` uses REJECTED, because APPROVED needs the same permission and would start the build. It needs a pending build made for this test.
3. `sa-ci-submit` "cannot reach `strathe-studies`" is tested with eight reads and calls, a Batch job and impersonation, not with every service.
4. Not tried: creating a service-account key, because a success would leave a key behind.

**To confirm in the first real run; each would be inconclusive, never a pass:** that Batch, Cloud Run, Cloud Build and Firestore name the permission in their refusal (Google's page shows it for one API; Firestore may only say "Missing or insufficient permissions"), and that `tokeninfo` names the account of a service account's token and takes the token in the body. **One run covers one account:** each runner, and the watchdog of each project, needs its own.
**What the owner's side must provide:** the list of targets, kept outside the repository because it names the owner's account and paths; a probe object under `results/p-0-5-probe/`; and the pending build.

**Tests (PC, exploratory):** `tests/security`: 148 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. 52 rules broken on purpose, each noticed by its named test. `tests/ci`, `tests/packaging` and `tests/cloudbuild`: 272 passed. `stats_lint.py`: ok. **Not tested here:** a real `EACCES` and the user's name from the system, because this PC runs Windows.
**GitHub runs the full suite for this branch,** because `security/` isn't on the fast path's list; `scripts/ci_select.py` isn't my file.
**Next:** the review, then the data-engineer's independent run.

## 2026-12-27: T0-10A, the review at 668fbba: the three findings are fixed, and one attempt is added
1. **P-0.9 through `sa-ci-submit`:** it now gets all of P-0.9's Google attempts. A test compares the lists of the agent, `sa-ci-submit` and `sa-build`: the same, except for the credential files, which only the agent's user opens.
2. **`sa-build` is the seventh identity:** the impersonations, the Batch jobs in both projects and P-0.9's Google attempts, with its token from the metadata server. The docstring says that "nobody" also needs a complete listing of the roles, by `infra/projects/check.py`.
3. **A possible hole is said aloud:** its line starts with "THIS MAY BE A HOLE", and it is still inconclusive. That covers every HTTP 400, any 400, 403, 404 or 405 of the coordinator that isn't Google's own refusal, and, my addition, a refusal that names another permission: a deployment refused for `iam.serviceaccounts.actAs` may hold `run.services.update`.
4. **Asked for with A-101:** creating a build in `strathe-studies`, with an empty build. Starting the trigger isn't tried; the program says that the attempts to edit it and to create a build need the same permission.

**Now:** agent 25 attempts, owner 12, `sa-ci-submit` 31, `sa-build` 23, `sa-studies-submit` 10, runner 14, watchdog 14.
**Tests (PC, exploratory):** `tests/security`: 158 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. 59 rules broken on purpose, each noticed by its named test. `tests/ci`: 125 passed. `stats_lint.py`: ok. Still nothing attempted for real.

## 2026-12-27: T0-31, the working accounts, the jobs network and Firestore (branch agent/validation-t0-31, from main at 60446fe)
**Status: ready for review and the data-engineer's independent run.** Tested against the fake cloud only. The last part of done_when, `check.py` on the live projects, comes after the owner's apply.
**Plan:** section 2c, the identity table (v8.15), Private Google Access, A-060, A-067, A-068, A-100, A-101. **Files:** `infra/projects/` and this log.

**What there is now.** The README has the table of accounts, the reason for 8 and 4 runners, what IAM can't express with the code that holds each limit, and the price pages. Every permission has its Google page in `sources`; a permission without one is refused. `apply.py` makes every project first and gives access afterwards, because the studies coordinator uses two buckets of `strathe-ci`. `check.py` now also fails on an unknown service account, and ends with one `HOLDS` line for every role anyone has.
**The dry run is more truthful than before:** while one service was still off, it read nothing, and would have listed buckets that exist as missing. Now it reads whatever is on. A test compares it with what `apply.py` then runs: the same commands, except the removal of Google's builder role in `strathe-studies`, which it announces in words.

**To decide. I put none of this in the config, because the table doesn't have it:**
1. **No job can run yet with only the table's rights (blocks the first real job).** Google asks two things of a job's account that a runner lacks: `batch.states.report` (in `roles/batch.agentReporter`) and, for logs, `logging.logEntries.create`. The runners must also be able to read the image registry `strathe`, those of `strathe-studies` across projects. None of these is a storage permission, so the table's "Cannot" stays true. **I recommend** an amendment that names the three.
2. **The table contradicts itself on checkpoints in CI.** It gives both coordinators `checkpoints/`, but the only bucket for them, `strathe-checkpoints`, is in `strathe-studies` and may hold what was made from partner data, while each coordinator may read only the tiers of its own project. So `sa-coordinator-ci` has **no** checkpoint access here, and a CI job with checkpoints can't get a token. **I recommend** a small bucket for them in `strathe-ci`. P-0.10 needs to know, if its test job has checkpoints.
3. **The coordinator can't see whether the watchdog's heartbeat is stale:** the plan has it as a metric, and no coordinator may read metrics. **I recommend** that the watchdog also writes it to Firestore, which both may already use. Then no right is added.
4. **Cancelling a job:** Google's pages name no permission for it, only the role Batch Job Editor. By elimination it is `batch.jobs.delete`, and that is what the watchdog has. **Not confirmed.** The first real cancellation (P-0.10) shows it. If it is wrong, the watchdog can't cancel, so test this before any job that costs more than cents.
5. **Not in the task's list, so not done:** `sa-build` in `strathe-studies` (the table and T0-10A's `security/attempts.py` have it in both projects), and the coordinators' right to read the billing export. For the rest, `attempts.py` and this config agree on every account and project.

**What the owner should expect:** Batch and Firestore may switch on further Google services. `check.py` then fails and names them, as with Cloud Build (T0-28), until they are reviewed. In `strathe-studies`, Google's older Cloud Build account may not exist yet; then the very last step stops, with everything else done.

**Older tests that I changed, because the config allows more now, and no rule is weaker:** Batch in `strathe-studies` was the example of an unknown service there; it is `run` now, and Batch in `strathe-store`. Cloud Build's services and agents are now tested as refused in `strathe-store` only, because `strathe-studies` has Cloud Build. The tests of `sa-build` take only that account away, not all of them.

**Tests (PC, exploratory):** `infra/projects`: 532 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5 (274 before). The accounts are compared with the plan's table written out by hand in the test, not with `config.json`. 63 wrong states of the cloud each give exactly one failure, in the right place. **Breaks in the code itself:** all tests pass unbroken; 60 of 60 are noticed. At first 58 were: one case was missing (`iam.serviceAccounts.setIamPolicy`), and a database with another name.
**Not tested:** the real Google Cloud, how the real `gcloud` prints networks and databases (the field names are from its REST pages), and macOS. `calibration/` wasn't run, because nothing there changed.
**Merging:** T0-10A (PR 161) also adds to the end of this log. Whichever comes second merges `main` and keeps both sides' entries.

## 2026-12-27: T0-31, the four low findings of the data-engineer's run (`46bde14`) are fixed
1. **HMAC keys:** `check.py` lists them in every project, and any key fails, an inactive one too. (`gcloud storage hmac list`, Google's reference page, read 27 Dec 2026. Without `--all` it leaves out deleted keys, which no longer work.)
2. **A VM's own external address:** `check.py` reads the VMs too, and fails on any `accessConfigs` or `ipv6AccessConfigs`. A job's VM without them passes.
3. **The default Compute Engine account:** the same two reads as for our own accounts, so a key or anyone who may act as it fails.
4. **The missing test** is there: a role that already exists and allows too much is given to nobody.
5. **From the run's notes:** `config.json` is refused if an account gets any `roles/iam.*` or `roles/storage.*` on a whole project, and in a bucket any Google role but the ones for creating or reading objects. That is a little wider than the three names asked for, because others do the same harm. Nothing in today's config is affected.

**A mistake of mine that finding 3 brought up:** the fake cloud left Google's default account out of its list, so my earlier test that this account may exist proved nothing. The fake now lists it, and the test fails when the rule is taken out.
**Tests (PC, exploratory):** `infra/projects`: 548 passed, 0 failed, 0 skipped, on Python 3.14.6 and 3.13.5. 71 wrong states of the cloud, each with exactly one failure in the right place. All tests pass unbroken, and 71 of 71 breaks in the code are noticed.
**Not tested:** as before, the real Google Cloud and what the real `gcloud` prints.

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
