# File listings (T0-04L): raw public datasets

Names, sizes and SHA-256 of the raw public datasets Strathe holds, made by the owner on 25 Dec 2026 for
the registry (plan Phase 0 step 3). Nothing from restricted data is here.

| File | What |
|---|---|
| `drive.tsv` | The archive drive's `01_raw_logs/public/`, one row per file |
| `mac.tsv` | The Mac's raw public datasets, one row per file, KTH Marinarium's included (its raw folder sits inside a working folder, `sensor_data/marinarium/raw/`) |
| `pc.tsv` | The PC's raw public datasets, one row per file |

**Columns:** `path_or_code` (the file's path), `bytes`, `sha256`, `class` (always `open` here).

**Totals**

| Where | Files | Size |
|---|---|---|
| Drive `01_raw_logs/public/` | 404 | 10.35 GB |
| Mac | 351 | 1.95 GB |
| PC | 334 | 1.25 GB |

**What is not in Git, and why.** Plan §2e (A-082) keeps partner file names, counts and hashes in the
private record on the restricted volume, with only that record's SHA-256 in Git. Listing only the
partner rows' paths in code form wasn't enough: a hash would let anyone holding the file confirm we have
it. So these are in the private record, not here:
- every partner row, and every total or count of partner files;
- every derived or working folder, on any machine: converted copies (`02_converted/`), run folders
  (`03_runs/`), move logs, and the sensor-study folders on the Mac and the PC. Files were classed by name,
  so a partner-derived file with a neutral name could sit in any of them. They enter Git only after the
  owner has confirmed which are open;
- notes for T0-02 (restricted volume) and T0-04 (records) on where partner data sit.

**Held, but not listed file by file here:**
- **OOI REMUS** (plan §2e): its files are only inside a drive run folder (`03_runs/`), so they wait with the other derived folders. T0-04 records them from there.
- **Converted copies** inside the raw folders: the DFKI tether data's `strathe_csv` and `strathe_csv_tether` folders, and `other_public_logs/px4/ulog2csv/` (made from the `.ulg` beside it). Plan §2e lists converted copies under the raw file they came from, which T0-04 does.
- **Working folders** inside the raw folders: `gazebo_public_models/lab/` (an ingest report, fits, plots and reports of ours).
- **The PC's `tryton/data/raw/`:** not the files as published. Checked on the PC on 26 Dec 2026: of its 46 files, 1 is identical to the reference dataset's file of the same name, and the other 45 are identical once their Windows line endings (CRLF) are converted to LF. So it is a copy of the reference dataset with Windows line endings, three of its files also copied into a test subset.

The private record's SHA-256 is added to the registry once it is on the restricted volume (T0-02).

**How files were classed.** By file and folder names only, never by opening restricted files. Every
path here was scanned for partner, vehicle and site names; the only match is a public MOOS example log,
`moos/alpha.alog`.

**The drive's `MANIFEST.sha256`** was brought up to date on 25 Dec 2026, and the old manifest is kept on
the drive.

**Not listed:** our own code checkouts and git worktrees, and every `.git` folder (a published repository, such as
`gazebo_public_models/bluerov2_gz/`, is listed whole without it); Python and Node environments (2,437 files of interpreters, libraries, package manifests and a .gitignore in the DDS peer folder `other_public_logs/dds_peers/`, whose recordings are listed); simulator environments; and personal files.
