# T0-01: the encrypted cloud copy of the archive drive

Plan §2d, A-084, A-091; within the $300 credit only (A-090). The owner runs this; agents never do.

`archive_copy.py` copies every file in the drive's `MANIFEST.sha256` to the two archive buckets in
`strathe-store`, then proves the copy:

| Data | Where it goes | How it is checked |
|---|---|---|
| Open (your own and public data) | `gs://strathe-archive-open/Strathe_Data/`, as it is | `rclone check`: each object's MD5 against the local file |
| Restricted (partner data and private records), one group per partner | `gs://strathe-archive-restricted/<group>/`, **encrypted on the Mac first**, file and folder names included | `rclone cryptcheck`: each local file re-encrypted with the object's nonce and compared |

Before anything is uploaded, every file on the drive is checked against its SHA-256 in the manifest. With the cloud
check, that means every manifest file verifies in the cloud copy (T0-01's finish line). After the upload, a seeded
random sample is downloaded and decrypted into a private temporary folder, each file's SHA-256 is compared with the
manifest, and the folder is deleted.

## Before the first run

1. **PR 125 is merged and you have run `infra/projects/apply.py`,** so `strathe-store` and its two archive buckets
   exist.
2. **One passphrase per restricted group, in your password manager.** Let it generate them: at least 20 characters,
   24 or more is better. Paste them when asked; never type them into a chat. Losing one makes that group's cloud
   copy unreadable for ever, which is also how a partner's data are destroyed on request (§2d).
3. **Your password manager's recovery kit is printed and kept somewhere else (A-088).** Do this before the first
   upload: the passphrases are the only way to read the restricted copy.
4. **The classes file,** outside Git, for example `~/strathe_private_pending/archive_classes.json` (folder mode 700).
   The script refuses one inside a Git working tree. It may hold partner folder names, so it never goes in Git
   (A-082, A-093):

   ```json
   {
     "open": ["README.md", "MANIFEST.sha256", "_move_logs/", "01_raw_logs/<an open folder>/"],
     "restricted": {
       "partner_a": ["<partner_a's folders, each ending in />"],
       "partner_b": ["<partner_b's folders>"],
       "owner_private": ["_registry_private/"]
     }
   }
   ```

   A prefix ending in `/` is a folder; anything else is one exact file. **Every manifest file must match exactly one
   entry.** A file that matches none, or two (an open folder that contains a partner folder, say), stops the script
   before anything is uploaded, so a forgotten partner folder can't fall into an open one. List the open folders
   one by one rather than as one broad prefix. The error gives counts only, never paths.
5. **rclone** (installed: `rclone version`; the run records its version).

## The run (at the Mac, about 1 to 3 hours for tens of GB)

The drive may be mounted only while no agent runs on the Mac (§2d, until T0-02). The script checks this and refuses
if the `strathe-agent` account has any process.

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
   manifest doesn't list (those aren't copied); and an illustrative cost.
4. Run it. It asks for each group's passphrase twice:
   ```bash
   python3 scripts/archive/archive_copy.py run --root /Volumes/Expansion/Strathe_Data --classes ~/strathe_private_pending/archive_classes.json
   ```
   It ends with `VERIFIED` or `REFUSED: <reason>`. Running it again is safe: rclone copies only what is missing, and
   `--immutable` refuses to change an object already in the cloud.
5. Eject the drive, then remove the login from step 2:
   ```bash
   gcloud auth application-default revoke
   ```
6. Restart the orchestrator (unlock its keychain first after a restart of the Mac).

**The run record** is written to `Strathe_Data/04_cloud/archive_runs/t0-01_<UTC time>.json`, whatever the result. It
holds the manifest's SHA-256, file counts and bytes per group, each check's result, the sample's seed and result, and
the rclone version. It holds no path and no partner name, so it can be cited in the ledger. A refusal records rclone's
exit code only; the full error, which names files, goes to your terminal.

## Cost (from the credit)

- **Writes:** about $0.50 per 10,000 objects in Archive storage, so about $8.50 for 169,300 files. That is most of the
  cost. `plan` prints the figure for today's manifest. Refresh the price before the run (A-076).
- **Storage:** a few cents a month for tens of GB. Archive storage charges each object for at least 365 days.
- **Checks and the sample:** `cryptcheck` reads a small header of each encrypted object; the sample downloads at
  most 500 MiB. Cents.

## Restoring

```bash
python3 scripts/archive/archive_copy.py restore --root /Volumes/Expansion/Strathe_Data --classes ~/strathe_private_pending/archive_classes.json --group partner_a --dest /path/to/empty/folder
```

`--group open` restores the open data. Each restored file is compared with the manifest, and the command exits 1 if
any is missing or different. A wrong passphrase restores nothing.

## Known limits

- **Who uploads.** §2d says only `sa-archive-open` and `sa-archive-restricted` write to `strathe-store`. Those accounts
  don't exist yet, so this first copy is made with your own login. `--immutable` stops the script from changing or
  deleting anything already there.
- **The cloud side of the check is MD5** for open data (Cloud Storage keeps an MD5 for each object rclone uploads), tied
  to SHA-256 by the local check that runs first. The sample restore compares SHA-256 directly.
- **Files the manifest doesn't list aren't copied.** `plan` and the run record count them; update the manifest first if
  they should be.
- **The agent check sees only the Mac.** It stops the run while `strathe-agent` has any process.

## Tests

Synthetic data only. The end-to-end tests run the real rclone, with a local folder standing in for Cloud Storage
(skipped if rclone isn't installed):

```bash
python3 scripts/archive/test_archive_copy.py
```
