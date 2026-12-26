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
