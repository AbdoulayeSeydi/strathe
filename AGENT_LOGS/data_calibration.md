# data_calibration log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-25 · T0-03 · Data registry schema and validator (branch `agent/data-t0-03`)

**Problem.** Nothing recorded what data Strathe holds, whether it may be used, or what it has been used for, so an unlicensed or
already-used dataset could pass unnoticed (plan §2e, Phase 0 step 3, A-077, A-079 to A-082).

**Files changed** (all new, except this log)
- `data_registry/schema/`: `source`, `partner_source` and `vehicle` schemas (JSON Schema), and a README for whoever writes records.
- `scripts/registry_check.py`: checks each record against its schema, then the rules between fields and records. The rules are listed
  at the top of the script.
- `tests/registry/test_registry_check.py`: made-up records only.

**Tests** (PC, exploratory; Python 3.13.5, PyYAML 6.0.3)
- `python -m pytest tests/registry`: 91 passed in 1.63s. This covers the task's finish line: a missing, empty, blank or invalid
  `rights_status` or `licence_scope` is rejected in both source and partner records.
- `python scripts/registry_check.py`: ok: 0 records (records are T0-04)
- `calibration/` is untouched, so its suite wasn't run.

**For the reviewer to check or decide**
1. **Paths.** The plan has one `data_registry/schema.json`, with records in `sources/` and `vehicles/`. The tasks have
   `data_registry/schema/` and `data_registry/records/`. I followed the task. The check finds records in any subfolder, so T0-04 can
   use either layout.
2. **Partner records have their own schema** with no field for names, sessions, files, counts or hashes (A-082). Their IDs must look
   like `partner_a_pool`.
3. **`CLEARED` is strict.** It needs a scope that covers the data, the saved licence text or the owner's written confirmation,
   attribution, and commercial use, derived models, cloud storage and archive copies all `allowed`. `declared_on_dataset` always needs
   the owner's confirmation (A-081).

**Limitations**
- It can't recognise a partner's name typed into another record's free text.
- It checks records, not data: it doesn't open files, compare them with the listings, or confirm that a licence says what the record
  claims.
- Not built here: refusing jobs by gate (P-1.9), passing rights on to derived files (P-0.16), and counting vehicles for a claim
  (P-1.12). The fields they need are in the schemas.
- The checker reads only the JSON Schema keywords these schemas use, and refuses any other, so no new package was needed.

**Dependencies on other agents**
- **owner, T0-04L:** T0-04 needs the file listings. The listing format isn't fixed anywhere; one row per file with path, bytes and
  SHA-256 would do. **Listings of partner folders must not be committed as they are:** they hold file names, counts and hashes,
  which A-082 keeps out of Git. T0-04L's "listings committed" needs an exception for them.
- **platform, T0-08:** `strathe-t1` should run `pytest tests/registry` and `python scripts/registry_check.py`.

**Plan references.** §2e, Phase 0 step 3; A-072, A-077, A-079, A-080, A-081, A-082, A-085; prepares P-1.9, P-1.12 and P-0.16.
