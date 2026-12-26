# File listings (T0-04L)

Names, sizes and SHA-256 of every dataset Strathe holds, made by the owner on 25 Dec 2026 for the
registry (plan Phase 0 step 3). Nothing from inside a restricted file is here.

| File | What |
|---|---|
| `drive.tsv` | The archive drive's `01_raw_logs/` and `02_converted/`, one row per file |
| `runs_summary.tsv` | The drive's `03_runs/` and `_move_logs/`, one row per folder |
| `mac.tsv` | Data folders on the Mac outside the drive, one row per file |
| `pc.tsv` | Data folders on the PC, one row per file |

**Columns.**
- `path_or_code`: the file's path for open data, or a code for partner data.
- `bytes` and `sha256`.
- `class`: `open`, `partner_a` or `partner_b`.

`runs_summary.tsv` has these columns instead:
- `files` and `bytes`;
- `tree_sha256`, the SHA-256 of the folder's sorted `sha256  path` manifest lines;
- the number of partner files in the folder;
- `class`, which is `mixed` when an open folder holds partner files.

**Codes.** A partner file appears as `partner_x/<drive|mac|pc>/<group>/fNNNNNN.ext`.
- The table linking codes to real paths, and the script that made it, are on the drive only (restricted area).
- They must never enter the repository.
- Codes are fixed for this listing date. A new listing gets new codes and a new table.

**How files were classed.** By file and folder names only, never by opening restricted files.
- Where a name shows a partner, the file is classed restricted (cautious).
- Where it doesn't, the file is missed. Some partner-derived outputs have neutral names, such as fit folders on the Mac.
- So T0-04 treats every `mixed` folder, and the Mac's fit outputs, as possibly partner-derived until the owner confirms.

**The drive's `MANIFEST.sha256`** was brought up to date at the same time.
- It now has 169,300 files: the 166,148 of 24 Dec plus 3,152 files it lacked.
- Two partner_a run logs changed after 24 Dec.
- The old manifest is kept on the drive.

**Totals**

| Where | Open | partner_a | partner_b |
|---|---|---|---|
| Drive `01_raw_logs/`, `02_converted/` | 11,608 files, 20.3 GB | 1,364 files, 10.5 GB | 1,825 files, 1.3 GB |
| Drive `03_runs/`, `_move_logs/` | 5 folders and the README open; 6 folders and `_move_logs` mixed | 1 folder, 1,300 files | 1 folder, 118,308 files |
| Mac | 4,565 files, 4.2 GB | 2,607 files, 10.4 GB | 484 files, 1.2 GB |
| PC | 1,463 files, 2.1 GB | none | none |

**Not listed:**
- code checkouts and git worktrees;
- Python and simulator environments;
- run folders on the Mac outside the drive (tether, triage, escort);
- personal files.

**For T0-02 (restricted volume) and T0-04 (records):**
- Partner_b-derived files sit in open folders: log-format tests, vehicle descriptions, prepared sessions, six `03_runs` folders and `_move_logs`.
- Partner_a's originals are still on the Mac (two folders and two zip files in Downloads), and so are partner_a-derived sensor files.
- Partner_b has a project folder on the Mac.
- The PC holds no partner data by name.
