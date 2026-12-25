# Agent task board

**Status: setup only. Phase 0 has not started.** Nothing below begins until the owner says go.

| # | Task (plan step) | Agent | Owns these files | Done when | Waits for | Status |
|---|---|---|---|---|---|---|
| 1 | Cloud copy of the drive (step 1, A-084) | A with you | `scripts/archive/` | Every file in `MANIFEST.sha256` verifies in the cloud copy | gcloud on the Mac, paid account | Pending |
| 2 | Encrypted volumes, ownership on (step 2) | you, from D's runbook | `docs/runbooks/drive.md` | Agent account can't read the restricted volume; every file verifies | 1 | Pending |
| 3 | Registry of data already held, then external list (step 3) | D | `data_registry/` | Every dataset has a rights status and scope | — | Pending |
| 4 | Plan, ledger, amendments, audit hash (step 4) | B | `proofs/`, `LEDGER.md` | P-0.1 and P-0.2 pass, lint in baseline mode | — | Pending |
| 5 | Packaging and image (step 5) | B | `pyproject.toml`, `uv.lock`, `Dockerfile`, `toolchain.lock` | Image builds from a clean checkout | 4 | Pending |
| 6 | Projects, budgets, quotas, buckets (step 6) | C writes, you apply | `infra/` | Settings match §2c, checked by script | #17, #22 | Pending |
| 7 | Cloud Build trigger, `strathe-t1`, merge script (step 7) | C | `cloudbuild.yaml`, `scripts/merge.sh` | A PR without a green check is refused | 5, 6 | Pending |
| 8 | P-0.8 reproducible image (step 8) | B | `tests/proofs/` | Two builds give equal digests | 7 | Pending |
| 9 | Agent account and credential boundary (step 9) | D | `security/` | P-0.5 and P-0.9 pass | 6 | Pending |
| 10–14 | Coordinator, watchdog, runner accounts, export, deletion rehearsal | C and D | per task, set when they start | Their P-0 checks pass | as the plan says | Pending |
| 15 | `CLEAN_REFERENCE` as a cloud job (step 15) | A | — | Re-runs from its manifest | 8, 11 to 13 | Pending |
