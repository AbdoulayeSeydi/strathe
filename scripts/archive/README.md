# T0-01: the encrypted cloud copy of the archive drive

Plan §2d, A-084, A-091; within the $300 credit only (A-090). The owner runs this; agents never do.

`archive_copy.py` copies every file in the drive's `MANIFEST.sha256` to the two archive buckets in
`strathe-store`, then proves the copy:

| Data | Where it goes | How it is checked |
|---|---|---|
| Open (your own and public data) | `gs://strathe-archive-open/Strathe_Data/`, as it is | `rclone check`: each object's MD5 against the local file |
| Restricted (partner data and private records), one group per partner | `gs://strathe-archive-restricted/<group>/`, **encrypted on the Mac first**, file and folder names included | `rclone cryptcheck`: each local file re-encrypted with the object's nonce and compared |
| `MANIFEST.sha256` itself, which names and hashes every file, partner files included (A-082) | Its restricted group, encrypted, as `_manifests/MANIFEST.<its hash>.sha256` | `cryptcheck` |
| The classes file, so a restore needs neither the drive nor your local copy | Next to the manifest, encrypted, as `_manifests/CLASSES.<manifest hash>.<its hash>.json` | `cryptcheck` |
| A manifest of the open files only | `gs://strathe-archive-open/Strathe_Data/_manifests/MANIFEST.open.<its hash>.sha256` | `check` |

Before anything is uploaded, every file on the drive is checked against its SHA-256 in the manifest. With the cloud
check, that means every manifest file verifies in the cloud copy (T0-01's finish line). After the upload, a seeded
random sample (at least one file from every group) is downloaded and decrypted into a private temporary folder, each
file's SHA-256 is compared with the manifest, and the folder is deleted.

## Before the first run

1. **The two archive buckets exist and are right.** `infra/projects/apply.py` makes them, empty, in `us-east1` (T0-45); this
   script doesn't make them: it gives rclone no project number, and rclone can't make a bucket without one. In this order,
   from `main`:
   1. `python3 infra/projects/apply.py`, which only shows the commands;
   2. `python3 infra/projects/apply.py --apply`;
   3. `python3 infra/projects/check.py`. It must end with `0 failed` and show `PASS  strathe-store: bucket strathe-archive-open` and
      `PASS  strathe-store: bucket strathe-archive-restricted`. If either says `FAIL` or `NOT CHECKED`, don't upload: a bucket's
      region can't be changed later, and Archive storage charges each object for at least 365 days.
2. **One passphrase per restricted group, each different, in your password manager.** Let it generate them: at least
   20 characters, 24 or more is better. Paste them when asked; never type them into a chat. The script refuses two
   groups with the same passphrase (A-084: one key per partner, so one can be destroyed alone), and refuses a
   passphrase that can't read what is already stored for its group. Losing one makes that group's cloud copy
   unreadable for ever, which is also how a partner's data are destroyed on request (§2d).
3. **Your password manager's recovery kit is printed and kept somewhere else (A-088).** Do this before the first
   upload: the passphrases are the only way to read the restricted copy.
4. **The classes file,** outside Git, for example `~/strathe_private_pending/archive_classes.json` (folder mode 700).
   The script refuses one inside a Git working tree. It may hold partner folder names, so it never goes in Git
   (A-082):

   ```json
   {
     "open": ["README.md", "01_raw_logs/<an open folder>/", "01_raw_logs/<another open folder>/"],
     "restricted": {
       "partner_a": ["<partner_a's folders, each ending in />"],
       "partner_b": ["<partner_b's folders>"],
       "owner_private": ["MANIFEST.sha256", "_move_logs/", "_registry_private/"]
     }
   }
   ```

   - A prefix ending in `/` is a folder; anything else is one exact file.
   - **`MANIFEST.sha256` must be in a restricted group.** It names and hashes every partner file; the script refuses
     it in the open group. The same goes for anything else that lists partner files, such as `_move_logs/`: put it
     in a restricted group unless you have checked that it names no partner file.
   - **Every manifest file must match exactly one entry.** A file that matches none, or two, stops the script before
     anything is uploaded. The error gives counts only, never paths.
   - **What this can't catch:** a partner folder or file you forgot, sitting inside a folder you listed as open. So
     list the open folders one by one rather than as one broad prefix, and read what the script shows you (below).
5. **rclone** (installed: `rclone version`; the run records its version).

## The run (at the Mac, about 1 to 3 hours for tens of GB)

The drive may be mounted only while no agent runs on the Mac (§2d, until T0-02). `run` and `restore` check this
and refuse if the `strathe-agent` account has any process.

1. Stop the orchestrator: in its terminal type `/exit`, then `exit` until that account's shell is closed. Check that
   this prints nothing:
   ```bash
   ps -U strathe-agent -o pid=
   ```
   The PC's agents can't reach the Mac's drive, so they can keep running.
2. Let rclone use your Google login for the upload (this opens your browser):
   ```bash
   gcloud auth application-default login
   ```
3. Plug in the drive. Then see what would be copied. This reads only file sizes and uploads nothing:
   ```bash
   python3 scripts/archive/archive_copy.py plan --root /Volumes/Expansion/Strathe_Data --classes ~/strathe_private_pending/archive_classes.json
   ```
   It prints, for each group, the number of files, the size and where they go; how many files on the drive the
   manifest doesn't list (those aren't copied); and the cost from the credit (below).
4. Run it:
   ```bash
   python3 scripts/archive/archive_copy.py run --root /Volumes/Expansion/Strathe_Data --classes ~/strathe_private_pending/archive_classes.json
   ```
   - **First it lists every folder that holds files for the open bucket, which isn't encrypted,** at any depth,
     with the number of files directly in it. It also writes every open file's name to
     `open_files_<manifest hash>.txt`, next to your classes file (readable by you only). Read both: a partner file
     sitting loose in an open folder shows only in that file. If anything holds partner data, stop and fix the
     classes file. Otherwise type `UPLOAD OPEN`. Anything else stops the run, and nothing is uploaded.
   - Then it asks for each group's passphrase twice.
   - It ends with `VERIFIED` or `REFUSED: <reason>`.
   - Running it again is safe. rclone copies only what is missing, and `--immutable` refuses to change an object
     already in the cloud. When the drive gains files, the new manifest is stored under its own hash, next to the
     old one.
5. Eject the drive, then remove the login from step 2:
   ```bash
   gcloud auth application-default revoke
   ```
6. Restart the orchestrator (unlock its keychain first after a restart of the Mac).

**The run record** is written to `Strathe_Data/04_cloud/archive_runs/t0-01_<UTC time>.json`, whatever the result, and
its SHA-256 is printed. It holds the manifest's SHA-256, file counts and bytes per group, each check's result, the
sample's seed and result, and the rclone version. It holds no path and no partner name. **It stays on the drive:** its
counts per partner are private (A-082), so the ledger cites only the record's SHA-256 and its result. A refusal
records rclone's exit code only; the full error, which names files, goes to your terminal.

## Cost (from the credit)

Prices for Archive storage in one region, from Google's price page as read on 26 Dec 2026. Refresh them before the
run (A-076); they are constants at the top of the script.

- **Writes:** $0.05 per 1,000 objects, so about $8.47 for 169,300 files, the two manifests and the classes file.
- **`cryptcheck` reads:** $0.05 per 1,000 encrypted objects, since it reads each one. At most about $8.47 if every
  file were restricted; less in practice. The bytes it reads are a small header per object.
- **The sample:** at most 500 MiB retrieved at $0.05 per GiB, about $0.02.
- **Listings** for the open check and **storage** (a few cents a month for tens of GB) come on top. Archive storage
  charges each object for at least 365 days.

`plan` prints these figures for today's manifest, so check its total before you run. It is far below the credit, but
not negligible.

## Restoring

**Without the drive** (what the copy is for): the manifest and the classes file come from the cloud, decrypted with
the passphrase of the group that holds them (`owner_private` by default):

```bash
python3 scripts/archive/archive_copy.py restore --group partner_a --dest ~/restored_partner_a
```

If more than one run has stored a manifest, it lists their names (hashes only) and asks you to choose one with
`--manifest <its first hex digits>`. Likewise, if you changed the classes file between runs, choose its version with
`--classes-version <the first hex digits of the second hash in CLASSES.<manifest>.<classes>.json>`; each run record
names the one that run used. A stored manifest or classes file whose content doesn't match the hash in its name is
refused.

**With the drive,** add `--root /Volumes/Expansion/Strathe_Data --classes ~/strathe_private_pending/archive_classes.json`
to use the drive's manifest and your local classes file instead.

`--group open` restores the open data. The destination must be new or empty, outside the drive and outside any Git
working tree, checked from the nearest folder that exists, and the drive check compares folders, not spellings (macOS
ignores letter case). It is created readable by you only (mode 700). `restore` also refuses while an agent runs, and
refuses a passphrase that can't read the group. Each restored file is compared with the manifest, and the command
exits 1 if any is missing or different, or if files came with it that the manifest doesn't list: nothing shows whether
those are good.

**Once `archive_pull.py` writes to the same copy (T0-14),** it adds files that no manifest of this script lists. To rebuild
a volume then, use its command, which takes the newest manifest that it stored, and names every file as good, damaged,
missing or not listed:

```bash
python3 scripts/archive_pull.py --config PRIVATE.json rebuild --group partner_a --dest /Volumes/New/Strathe_Data
```

## Known limits

- **Who uploads.** §2d says only `sa-archive-open` and `sa-archive-restricted` write to `strathe-store`. Those accounts
  don't exist yet, so this first copy is made with your own login. That needs an amendment (A-094, the owner's
  decision). `--immutable` stops the script from changing anything already there, but not your login.
- **The cloud side of the open check is MD5** (Cloud Storage keeps an MD5 for each object rclone uploads), tied to
  SHA-256 by the local check that runs first. The sample restore compares SHA-256 directly.
- **Files the manifest doesn't list aren't copied.** `plan` and the run record count them; update the manifest first if
  they should be. The count leaves out only macOS's own files, such as `.DS_Store`.
- **The agent check sees only the Mac.** It stops `run` and `restore` while `strathe-agent` has any process.
- **A forgotten partner folder or file inside an open folder** is caught only by you reading the list of open folders
  and the file of open file names.

## Tests

Synthetic data only. The end-to-end tests run the real rclone, with a local folder standing in for Cloud Storage.
Without rclone they are counted as skipped, and the run exits non-zero:

```bash
python3 scripts/archive/test_archive_copy.py
```
