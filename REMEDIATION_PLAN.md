# Strathe remediation plan (v8.21): implementation specification

**Date:** 22 Dec 2026 · **Based on:** `STRATHE_EXTREME_AUDIT.md`, fourteen engineering reviews (v1–v8.3), two independent reviews (one technical, one challenging the plan's assumptions), your list of 25 external data sources, and checks against `main` at `5cfce2d`
**Status:** the **implementation specification, frozen.** v8.4 was approved and committed on 22 Dec 2026. **v8.7 adds A-090 (25 Dec 2026): Google Cloud is used only within the $300 Free Trial credit, under no circumstances beyond it.** A kill switch on the whole billing account enforces it, and decisions #9, #17 and #22 are taken at their defaults (§14). The cost: the cloud copy of the archive lasts only as long as the credit (§2d). **v8.8 adds A-091 and A-092 (26 Dec 2026): the working buckets stay in the compute projects, and `strathe-store` holds only the archive,** because the kill switch stops every project, `strathe-store` included (§2c); **and `nearest_rank()` computes its rank exactly** (§0). **v8.9 adds A-093 (26 Dec 2026): both partners agreed to be named and to the partner-derived results already in the repository being public,** so the repository stays public and the name scrub (T0-18) is dropped; raw partner data stay private and encrypted (§2d). **v8.10 adds A-094 (26 Dec 2026): the first cloud copy of the drive is made with your own login,** because the two archive accounts don't exist yet; the login is revoked afterwards, and the copy is checked again through those accounts once they exist (§2d). **It also adds A-095: that first copy includes both partners' data, encrypted,** before their data-rights records exist and before P-0.12, under the permission you already gave (A-085, A-093). Every other partner upload still waits for P-0.12 (A-060). **v8.11 adds A-096 (26 Dec 2026): when a partner's data are deleted, the record with the file hashes stays on your private restricted volume, not in Git,** and the partner's entries leave `MANIFEST.sha256` and every copy of it (§2d). **v8.12 adds A-097 (26 Dec 2026): `strathe-t1` is built only when the owner's session asks for it,** what the builds cost is added up in the ledger, and each build has its own report folder (§2a, §2c). **v8.13 adds A-098 (26 Dec 2026): the older Cloud Build account, which Google's triggers need, may only create builds** (§2c); **and A-099, which corrects two storage paths** (§2c). **v8.14 adds A-100 (27 Dec 2026): the exact rule for each task's random seed, and a task may read its own job's results** (§2c). **v8.15 adds A-101 (27 Dec 2026): what the coordinator needs before it can submit a job:** how a job names partner data without showing them in Git, where its actual cost is kept, what its reservation holds, who charges a forgotten resource, what `sa-watchdog` writes, where the finalization runs, and how a study is requested (§2c, §2d). **v8.16 adds A-102 (27 Dec 2026): five gaps around what a job may cost and cancelled jobs:** how high a job's ceiling must be, how P-0.10 can show a cancellation by cost, that the coordinators may read `cancellations/`, what shows that a job was cancelled after its manifest, and that W counts the archive's cloud copy (§2c). **v8.17 adds A-103 (27 Dec 2026): what the first real job would have lacked:** what a job's account needs besides storage, checkpoints in `strathe-ci`, a heartbeat that the coordinator can read, an image that T1 has passed, the archive's cloud copy in a job's actual cost, and the coordinator's side of a study, of a job's log and of its end (§2c). **v8.18 adds A-104 (30 Dec 2026): money that the allowance didn't see yet:** late charges after a job's reconciliation, the cost of a forgotten resource during a new job's life, and the T1 builds' stop raised to $20 (§2c). **v8.19 adds A-105 (30 Dec 2026): the account from which the jobs' storage tokens are made,** because Google refuses to make one from the coordinator's own token (§2c). **v8.20 adds A-106 (30 Dec 2026): the time that a job's finalization needs,** which grows with its tasks and files (§2c). **v8.21 adds A-107 (1 Jan 2027): an account for the watchdog's timer, and Cloud Run's right to read the images for `strathe-studies`** (§2c).

v8.6 added the fixes from two independent reviews, as amendments **A-086 to A-089** (§16). Nothing was cut and none of your decisions changed:
- **Tests a correct method passes (A-086):** three statistical tests were sized so that even a perfect method would usually fail. They are resized.
- **Starting cleanly (A-087):** the code-checking rule starts by listing the code that already breaks it; HoloOcean stays outside official runs; the Free Trial's limits are stated.
- **The password manager (A-088):** it holds every key, so its recovery kit is kept off-site.
- **What to expect (A-089):** Phase 5 needs at least 29 new sessions that don't exist yet, and the first vehicle's fit will most likely be rated `FIT_CONDITIONAL`. The plan now says so.

v8.5 added your two decisions of 22 Dec 2026, as amendments **A-084 and A-085**:
- **One drive (A-084):** you have only the one external drive. The second copy is therefore an encrypted copy in Google Cloud Storage, in its own locked-down project. That needs a paid Google Cloud account, at well under $1 a month for today's data.
- **Using data for testing (A-085):** Strathe uses its data for internal testing, not commercially. Data you are allowed to use, including both partners' data by your decision, are used for testing now, with no emails required first. The emails and written terms are needed only before something leaves the project.

v8.4 added A-079 to A-083 (rights travel with the data, vehicles counted once, licence scope, data already held, wording of generality). v8.3 added A-071 to A-078 (archive permissions, deletion, simultaneous bounds, external data, the Phase 0 work list), v8.2 added A-064 to A-070, v8.1 added A-058 to A-063, v8 added A-051 to A-057, v7.2 added A-045 to A-050, v7.1 added A-038 to A-044 (Google Cloud as the authoritative platform), v7 added A-030 to A-037, v6.1 added A-015 to A-029, and v6 was v5 plus A-001 to A-014. The architecture, phase order and Vehicle Model Bundle are unchanged since v5. **Phase 0 is approved to start; partner data stay off the cloud until P-0.12's access tests pass (except the encrypted first archive copy, A-095), and Phase 2's statistical acceptance criteria freeze only with A-064 to A-066 and A-073 to A-075.** Each later phase freezes with these amendments before its components are built. From here the plan changes only by numbered amendments. No code has been changed.

**The objective.** Every engineering claim Strathe makes is **traceable, falsifiable, reproducible and bounded by evidence**. "Mathematically irrefutable" is not the standard; no complex physical simulator can meet it.

**The centre of the architecture is the Vehicle Model Bundle (§3).** Every calibration, simulator backend and fleet experiment consumes and produces versioned bundles with explicit provenance, compatibility and evidence.

**Where the work happens (§2c).** Code is written locally. Every authoritative test, calibration, study and simulation runs in **Google Cloud**: Cloud Build for T1 and Cloud Batch for T2/T3, from a clean, pushed commit, in an immutable container identified by digest.

**Document manifest.** This document has §0–§3 (including §2c, the execution platform, §2d, the archive, and §2e, external data), Phases 0–7, §10–§16 and Appendix A. Phase 0 commits it with its SHA-256 recorded in the ledger, and a check (P-0.1) fails if any manifest heading, the notation block (§0), the §2c execution-platform section, the §2d archive section, the §2e external-data section, or the IC-1 to IC-10 table (6A), is missing. Appendix A is also committed as its own script, so the numbers survive copy-paste.

---

## 0. Evidence kinds

| Kind | What it establishes | What it does NOT establish |
|---|---|---|
| **Theorem** | A property of the *equations*, for every input in a stated domain, under stated assumptions; checked symbolically (SymPy, every quantity a free symbol, as in `stress/prove_payload.py`) | That the code implements them |
| **Tested property** | The *code* satisfies a property on a designed domain: boundaries, extremes, and thousands of generated cases (Hypothesis shrinks failures to minimal counterexamples); by-construction arguments are written down | The property outside the tested domain |
| **Numerical diagnostic** | A property of *this run* within a stated tolerance, under stated assumptions, in the normalized objective of 2b | Exactness, global optimality, model correctness |
| **Statistical result** | A claim about noisy data at a stated confidence level, from a test fixed *before* the data were seen, using the right independent unit | Anything outside the population sampled |
| **Physical validation** | Agreement with real-vehicle trials the fit never touched, within a declared envelope | Agreement outside that envelope |

**Independence has two parts**, both recorded for every tested property:
- **Code independence:** is the reference separately written code, an external tool, or the same code path (`shared`)?
- **Derivation independence:** was the reference derived independently of the assumptions under test?

A closed-form solution is code-independent but shares the model equations. It checks their *implementation*, not their physical truth; only real data checks that. A check that repeats a computation with different numerical settings (e.g. two finite-difference steps) is a **sensitivity check**, not an independent reference.

**Notation and conventions used throughout (A-030, A-033):**
- **m_data** is the number of whitened scalar innovations entering the data fit (2b). **M_family** is the number of claims in a T2 coverage family (2d). They are unrelated, and the plain letter m is no longer used for either.
- **Every percentile, quantile and median is a nearest-rank order statistic.** The q-quantile of n values is the ⌈q·n⌉-th smallest (with k ≥ 1). For example, the 90th percentile of 37 windows is the 34th smallest, and a median is the ⌈n/2⌉-th smallest. No interpolated convention (NumPy's default linear, or any other) may be used. Implementations call one `nearest_rank(values, q)` function, tested on hand-computed cases (P-0.2).
- **`nearest_rank()` input contract (A-040):**
  - **Empty input** raises `ValueError`.
  - **q** must be a real number with 0 ≤ q ≤ 1, else `ValueError`. q = 0 returns the minimum (k = max(1, ⌈0⌉) = 1); q = 1 returns the maximum.
  - **The rank is exact (A-092).** k = ⌈q·n⌉ is computed in rational arithmetic, never in floating point, so it is right for every n. An int or a `fractions.Fraction` q is used as given. A float q stands for a level with at most three decimals: it is taken as the nearest multiple of 0.001 when it lies within 10⁻¹² of one, and refused with `ValueError` otherwise (pass a `Fraction` for any other level). This holds at the ends too: a float within 10⁻¹² of 0 or 1 is taken as 0 or 1. *Why this is safe:* levels on that grid are 0.001 apart, so the snap can't pick the wrong one; a three-decimal literal, or `1 - x` for one, lies within 10⁻¹⁶ of its level (largest seen: 8.2·10⁻¹⁷); and all 614,614 cases of every level from 0.000 to 1.000, written both ways, at n = 1 to 300 and up to 10⁷, give the hand rank. Plain floating point got 1,263 of a similar set wrong, such as `1 - 0.95` with n = 20.
  - **Ints of any size** are accepted as values. Values are sorted by their exact rational value (`as_integer_ratio`), so ints, Python floats and NumPy floats of any precision, `longdouble` included, compare exactly even when mixed (sorting a mixed list directly would let NumPy round a large int to a float).
  - **Non-finite values** (NaN, +∞, −∞) raise `ValueError`. Missing data is handled *before* this call by the rules that own it (A-044); it is never silently dropped here.
  - **Non-numeric values,** including booleans and strings, raise `TypeError`. Python ints and floats and NumPy integer and float scalars are accepted.
  - **Ties** follow the order statistic: `nearest_rank([1, 1, 3, 4], 0.50) == 1`.
  - **It returns an element of the input**, never an interpolated value.
- **One owner of the convention:** a lint rule (ruff `banned-api`) in Cloud Build T1 forbids `numpy.quantile`, `numpy.percentile`, `numpy.median`, `numpy.nanquantile`, `numpy.nanpercentile`, `numpy.nanmedian`, `statistics.median`, `statistics.quantiles` and pandas `.quantile()` / `.median()` in Strathe's statistical code. The only exemption is `nearest_rank`'s own test, where they serve as reference values.
- **Starting the rule (A-087):**
  - **"Statistical code" is listed by path** in `stats_scope.txt`: the modules that compute reported statistics.
  - **It starts in baseline mode.** The code already has 147 such calls in about 45 files. They are listed in a baseline file, and only **new** calls fail.
  - **The existing calls are replaced after `CLEAN_REFERENCE`,** under rule 2's sign-off. Replacing them changes results: an even-length median becomes the lower middle value.
  - **Ruff can't see pandas method calls** such as `.quantile()`, because it matches qualified names. A small syntax-tree check covers them.

**The proof ledger:** `proofs/LEDGER.md`. Each claim has an ID and these fields: claim, kind, independence (code and derivation), assumptions and scope, artifact, re-check test, date last passed, verification tier (§2a). Every computed number in this plan has its script in the ledger (Appendix A is the first). README claims cite only passing entries.

---

## 1. The audit against current `main`, plus two problems it missed

| Finding | Status on `main` | Note |
|---|---|---|
| F-01 basename dedup | **Confirmed**: `data_split.py:64` and `:251` | |
| F-02 silent 10 Hz default | **Confirmed**: `data_split.py:133`; `run_calibration.py:1114` | |
| F-03 restart selection | **Confirmed; the contract is the bug.** `_best_restart` (`optimizer.py:570`) deliberately picks the lowest cost (#79, from ALPHA RISE); `calibrate()` (`:782`) promises "best CONVERGED"; stability uses a different population | |
| F-04 fleet truth non-converged, 14/22 at bounds | **Confirmed** | |
| F-05 stale physics docstring | **Confirmed**: `dynamics_model.py:25–27`; 50 vs 22 parameters | It also calls a rotation a "mirror image" |
| F-06 RL uses the simple link | **Confirmed**: the `comm_channel` import at `fleet_env.py:58` | Closed only by P-6.15 (6B) |
| F-09 three policy seeds | **Confirmed** | |
| F-10 CI coverage | **Confirmed**: Windows only, hand-picked list | Actions runs (green 18 Dec); branch protection isn't enforced on the private free plan |
| F-11 no packaging | **Confirmed** | |
| F-14 ideal wrench | **Confirmed** | |
| "Calibrated" belief = truth | **Confirmed**: `run_fleet_experiment.py:66` | `PhysicsParamsBelief` exists |
| **F-22 held-out leak (sensor-suite path)** | **Confirmed**: `measured_noise()` reads an all-files median `noise_std` (`data_ingestion.py:1764`) that feeds the smoother σ and delays used in the fit | |
| **F-23 held-out sessions no longer confirmatory** | The reference held-out dates were scored many times and used to compare models; the partner pool test set is spent | |
| F-12, F-13, F-15–F-21 | Not re-checked line by line | Mostly hosting or later scope (§13) |

Line references were verified on 19 Dec 2026. Each phase re-verifies them at implementation time, since code moves.

---

## 2. Ground rules

1. **Feature freeze** until Stage 4 (§11) passes.
2. **Bug fixes change outputs; features don't.** Features are opt-in, off by default, identical when off. Each correctness fix ships with a before/after diff against CLEAN_REFERENCE and needs your sign-off.
3. **Two baselines, never confused:** `LEGACY_REFERENCE` (archived, hashed, provenance gaps recorded) and `CLEAN_REFERENCE` (re-run from a clean, tagged commit in a pinned environment, before any fix).
4. **Small PRs, one component and one workstream each** (§10).
5. **Job definitions live in the repo:** `jobs/*.yaml`, validated against `jobs/schema/`. Each covers the command, arguments, container image, machine, data, seeds, limits, cost and outputs (the full field list is in §2c). `scripts/cloud_batch_runner.py` submits them to Google Cloud and writes the manifest. `~/strathe_heavy` schedules only *local, exploratory* runs on the Mac and PC.
6. **Merge gate, described honestly:**
   - *Enforced (not adopted; decision #9):* server-side rules would make unapproved merges impossible (GitHub Pro, for a personally owned private repo). Today branch protection isn't enforced on the private repository.
   - *Procedural:* every merge goes through a repo script that checks the **Cloud Build T1 check (`strathe-t1`) on the exact head SHA**, then runs `gh pr merge --match-head-commit`. Acceptable for one contributor and never called enforced. It becomes insufficient with a second contributor.
   - *With GitHub Pro,* `strathe-t1` becomes a required status check on `main`.
7. **Resource gates:** before any large job (the coverage study, the fleet pilot, the benchmark), a small batch measures runtime, memory and failure rate. The full run is sized from those measurements, and a job that would exceed its budget is **reduced before it starts** (declared family or strata), never cut short after results appear.
8. **Rollback policy** (§12) applies everywhere.
9. **Authoritative results come only from Google Cloud** (§2c): a Cloud Build or Cloud Batch run of a **clean, committed and pushed** revision, in an image identified by digest, with a complete manifest. Local runs on the Mac or PC are development aids and are never cited in the ledger.

### 2a. Three verification tiers
| Tier | What gets verified | When |
|---|---|---|
| **T1 Core correctness** | Data leakage, split integrity, physics equations, numerical fit acceptance (including curvature on the selected restart), actuator limits and inversion, packet accounting, RNG matching | Mandatory before anything else uses the result |
| **T2 Product reliability** | Uncertainty method (synthetic), predictive uncertainty (real data), coverage of reported parameters, reproducibility, backend golden suites, independent validation, curvature on runners-up | Mandatory before the customer claims that depend on it (§3 use table) |
| **T3 Extended assurance** | Full parameter-wise coverage in every stratum, formal trajectory bounds, exhaustive environmental sensitivity, curvature on every restart | Expanded by risk; **never** a prerequisite for the first reference vehicle |

**Where each tier runs (A-043):**
- **T1:** in Cloud Build, inside the built image, on a PR head, **when the owner's session asks for it (A-097, §2c).**
- **T2 and T3:** in Cloud Batch, through the runner, behind resource gates.

A tier counts as passed only on its authoritative platform (§2c).

### 2b. Implementation principles
- **T3 is never a prerequisite** for the first reference vehicle. Effort goes to the physics, calibration and predictive claims that change customer decisions.
- **The T2 synthetic study is not the next six months.** Its family is set by the influence analysis (2d), its size by the resource gate, and predictive uncertainty comes before parameter characterization.
- **Promote code because it passes its declared gates**, never because its benchmark looks good.
- **Physical validation means real water:** actual BlueROV2 Heavy access, propulsion characterization, and independent trial recordings. Simulated results never substitute for it.
- **The fleet benchmark is not the product** until the vehicle models it runs on are trustworthy.
- **Tests check mappings, not just algebra.** For example, a frame transform is tested by mapping named basis vectors to their expected destinations; showing T·T = I only shows orthogonality.
- **Invariance tests for every normalization:** rescaling units or the objective must leave every verdict unchanged (P-2.10, P-6.16).

**The six standing principles** (carried into every phase):
1. Every vehicle model has a defined validity envelope.
2. Calibration quality is assessed separately from predictive performance.
3. Every simulation result has identifiable inputs, code and configuration.
4. Every backend demonstrates compatibility with the model bundle before it may load it.
5. Fleet studies distinguish oracle models from independently fitted models.
6. Physical validation is a separate requirement.

### 2c. Execution platform: code written locally, verified in Google Cloud (A-043)

**Division of labour.**

| Place | Role | Authoritative? |
|---|---|---|
| Local Mac (and PC) | Code is written here, by you and AI coding agents. Quick unit tests and exploratory runs are optional | **Never.** Nothing local is cited in the ledger |
| GitHub (private repo) | The source of truth. Every authoritative run names an exact commit SHA that exists on the remote | — |
| **Cloud Build** | Builds the immutable Docker image, runs T1 (fast tests, static checks, lint, packaging, integrity, regression), and reports `strathe-t1` on the PR head | **Yes, for T1** |
| **Cloud Batch** | Runs T2/T3: CLEAN_REFERENCE, calibrations, coverage and Monte Carlo studies, golden suites on heavy backends, fleet pilots and benchmarks | **Yes, for T2/T3** |
| Artifact Registry | Stores the images. Runs reference images **by digest** (`…@sha256:…`), never by tag | — |
| Cloud Storage | Datasets, results, checkpoints and exported logs, in separate buckets (below) | — |
| Secret Manager | Holds the sealed-set key only during the logged unseal window (5a) | — |
| **`strathe-coordinator`** (Cloud Run) with Firestore | **The only principal that can create Batch jobs.** Re-checks each job server-side, reserves its worst-case cost and a job slot in one transaction, then submits (A-055) | — |
| **Archive drive** (external, plugged into the Mac) and its second copy, **in Google Cloud Storage (A-084)** | A verified copy of **everything**: raw data, results, logs, images, the repository and the ledger (§2d, A-069) | A verified copy of an authoritative result, identified by the same SHA-256. Nothing is computed on it |
| Proof ledger | Each entry cites the result's manifest URI and its SHA-256 | — |

```
local edit ──► git commit ──► git push ──► GitHub (exact SHA)
                                              │  Cloud Build trigger, on the owner's `/gcbrun`
                                              ▼
                       Cloud Build: build image (pinned base by digest) ──► Artifact Registry (digest)
                                    run T1 inside that image ──► strathe-t1 status on the PR
                                              │
  cloud_batch_runner.py ─► strathe-coordinator: re-check, reserve W ─┴─► Cloud Batch job (image@digest)
                                              ▼
                       Cloud Storage: results/<job_id>/ (write-once) + manifest.json ──► LEDGER.md
                                              ▼
                       Archive drive (verified by SHA-256) ──► second copy: encrypted, in the strathe-store archive bucket (A-084)
```

**Repository layout added in Phase 0:**
```
strathe/
├── Dockerfile                 # base image pinned by digest; uv sync --frozen; non-root user
├── cloudbuild.yaml            # build → push → T1 in the built image → report → status
├── pyproject.toml
├── uv.lock
├── toolchain.lock             # digests of every build tool: Cloud Build step images, BuildKit, Dockerfile frontend, uv (A-056)
├── services/
│   ├── coordinator/           # Cloud Run: validate → reserve (Firestore transaction) → submit → release (A-055)
│   └── watchdog/              # Cloud Run job: deadlines, accrued cost, unregistered jobs, expired leases
├── jobs/
│   ├── schema/job.schema.json # every field below is required unless marked optional
│   ├── tier1.yaml
│   ├── clean_reference.yaml
│   ├── calibration.yaml
│   ├── coverage_study.yaml
│   ├── discrepancy_montecarlo.yaml
│   ├── fleet_benchmark.yaml
│   └── prices.yaml            # dated on-demand price table for the declared region, changed only by reviewed PR
├── scripts/
│   ├── cloud_batch_runner.py  # local checks (clean tree, pushed SHA) → coordinator → watch → finalize
│   ├── archive_pull.py        # cloud → archive drive: copy, read back, verify, receipt (A-069)
│   ├── delete_dataset.py      # a partner's deletion request: find every copy, delete, verify, tombstone (A-072)
│   ├── inspect_blind.py       # external data: names, types, counts and rates only; never values (A-077)
│   ├── refresh_prices.py      # compare prices.yaml with the published price list, open a PR (A-076)
│   └── merge_gate.sh
├── data_registry/
│   ├── schema.json            # every field of a source record (A-077)
│   ├── sources/<source_id>.yaml   # one record per source, external or already held: rights, access, channels, status
│   ├── vehicles/<vehicle_id>.yaml # one record per physical vehicle: design, configurations, sources, evidence (A-080)
│   └── deletions/             # tombstones (A-072)
├── proofs/
│   ├── LEDGER.md
│   ├── PLAN_AMENDMENTS.md
│   └── plan_calcs/
└── ...
```

**The clean-revision rule.** A local change that hasn't been committed and pushed can never enter a cloud run.
- **Cloud Build builds from GitHub's checkout of the SHA,** never from a local upload. `gcloud builds submit` from a working directory is not used for authoritative images.
- **The runner refuses to submit unless:**
  - the working tree is clean (`git status --porcelain` is empty);
  - HEAD exists on the remote;
  - `strathe-t1` passed for that SHA;
  - the image digest's `org.opencontainers.image.revision` label equals the SHA;
  - **T1 passed this very image (A-103):** a `build.json` under `results/ci/<sha>/` has `t1_exit` 0 and names this digest.
    - **Why:** the pipeline pushes the image before T1 runs in it, and before it compares the digest with that of an earlier build. So after a failed build and a later green one, two images can carry the SHA's label, and the check of the SHA is green. The label alone would let either run.
- **The coordinator repeats every remote check** (the SHA on GitHub, a green `strathe-t1`, the image label, the `build.json` of A-103), because a check made only on the client can be bypassed.
  - **In `strathe-studies` only the coordinator's checks count (A-103).** The approved build runs as `sa-studies-submit`, which may call the coordinator and nothing else, so it can read neither the image's label nor `build.json`. The runner there sends the build's ID and nothing else. No check is lost, and no account gets a right for it.
- **Inside the container,** the job re-checks that the image's revision label matches the manifest's SHA. On a mismatch it aborts before reading data.

**Who starts a T1 build, and when (A-097):**
- The trigger runs only after a comment `/gcbrun` on the PR (`--comment-control=COMMENTS_ENABLED`), never by itself on a push.
- **Only the owner's session writes that comment,** on a head whose review has no open finding, whose independent run has passed and is logged, and whose GitHub check `test` has passed.
- **Agents never write `/gcbrun` in a pull request,** not even as an example. All agents share one GitHub login, so this is a procedure, not a technical limit. A breach is logged at once.
- **Cost:** `proofs/LEDGER.md` keeps a running total of what the builds cost, against the $25 for shared overhead (decision #17, A-104). The owner's session gives each figure from `build.json`. **At $20 no further build is started, and the owner's session is told (A-104).**
- **No build is free.** Google's 2,500 free build minutes a month are for `e2-standard-2` machines in the default pool, and Google can change that (<https://cloud.google.com/build/pricing>, read 26 Dec 2026). The build uses `E2_HIGHCPU_8`, at $0.0156 a minute.

**Cloud Build pipeline (`cloudbuild.yaml`), in order:**
1. **Build deterministically (A-047)** with BuildKit, from the base image pinned by digest, with `uv sync --frozen`:
   - **the toolchain itself pinned (A-056):** every Cloud Build step image, the BuildKit builder image (so the BuildKit version), the Dockerfile frontend (`# syntax=docker/dockerfile:<version>@sha256:…`) and the uv binary are pinned by digest in `toolchain.lock`. A T1 lint refuses any image reference in the Dockerfile, `cloudbuild.yaml` or `jobs/` without `@sha256`. The same commit and lockfile are therefore always processed by the same tools: deterministic **by construction**, with P-0.8 as the check rather than the way a difference is discovered;
   - `SOURCE_DATE_EPOCH` = the **commit's** timestamp (`git log -1 --format=%ct <sha>`), and every file timestamp in the layers rewritten to it (BuildKit's `rewrite-timestamp=true` image output);
   - one platform, `linux/amd64`, with **no provenance or SBOM attestations attached to the image**: they embed build times and would change the pushed digest. Cloud Build's own provenance is kept outside the image;
   - Python bytecode compiled with `SOURCE_DATE_EPOCH` set, so `.pyc` files are validated by content hash, not by timestamp;
   - Python packages only from the lockfile's pinned, hashed artifacts. System packages come from the pinned base image or a dated snapshot mirror, never from a live `apt-get update`;
   - fixed numeric file ownership and permissions; no package caches or logs left in layers; `.git` excluded by `.dockerignore`.
2. **Label with deterministic values only:** the SHA (`org.opencontainers.image.revision`), the commit timestamp (`org.opencontainers.image.created`) and the `uv.lock` SHA-256.
   - **No build time, build ID or host name inside the image.** Labels are part of the image configuration, so they change the digest. v7.1 labelled the image with its build time, which would have given every build of one SHA a new digest and contradicted the non-hermetic rule below.
3. Push it to Artifact Registry and record the digest of the **platform image manifest** (not of an index). Tags are immutable, and cleanup policies never delete a digest cited in the ledger.
4. Run T1 **inside the pushed image**, so the tested image is the one Batch will use:
   - `pytest -m "not slow"`, the `proof` tier and the golden `stand_in` subset;
   - ruff, including the banned-API rule (A-040), and type checks;
   - P-0.1 and P-0.2.
5. Write the JUnit report and a T1 manifest to `results/ci/<sha>/<build id>/`: one folder per build, so a second build of a commit never replaces the first one's report (A-097).
6. Report `strathe-t1` to GitHub.
- **Timeout:** a declared time budget, not a default.
- **Machine:** a declared machine type.
- **The real build time,** build ID, builder version and Cloud Build's provenance go into the external build record `results/ci/<sha>/<build id>/build.json`, never into the image.
- **Reproducible builds (P-0.8):** two uncached builds of the same SHA must produce the same digest. This is checked in Phase 0, and again by a T2 job whenever the Dockerfile, `uv.lock`, `toolchain.lock` or the base digest changes. The build record lists every toolchain digest used.
- **Non-hermetic builds:** if two builds of the same SHA produce different digests, the build is non-hermetic. Because builds are now deterministic by construction, a difference is a real defect. It is investigated (§12), and the earlier digest stays the authoritative one.
- **Unrepeatable is not the same as non-deterministic:** if a pinned base layer or snapshot disappears upstream, the image can no longer be rebuilt, but the authoritative image is still in Artifact Registry by digest.

**Job definition (`jobs/*.yaml`): required fields.**

| Field | Contents | Why |
|---|---|---|
| `name`, `purpose`, `ledger_claims` | What the job establishes | Traceability |
| `tier` | T1 / T2 / T3 | Which project and approval path |
| `image` | Artifact Registry URI **@sha256 digest** | Exact environment |
| `git_sha` | Full SHA; must match the image label | Exact code |
| `command`, `args` | Entry point inside the container | Reproducible invocation |
| `machine` | Machine type, vCPU, RAM, boot disk, **machine series and minimum CPU platform** | Bitwise reproducibility depends on the CPU's instruction set and BLAS path (Phase 4) |
| `threads` | `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `OPENBLAS_CORETYPE`, `MKL_CBWR` where relevant | Floating-point determinism |
| `region` | One declared region | Data residency, cost, reproducibility |
| `provisioning` | `STANDARD` or `SPOT` | Spot only for checkpointed, retry-safe tasks |
| `task_count`, `parallelism` | Number of tasks; **maximum concurrent tasks** | Caps spending rate and quota use |
| `timeout_per_task`, `max_retry_count`, `retry_exit_codes` | Retries **only** on infrastructure exit codes (Spot preemption, host maintenance), never on a test failure | A failing test is never retried into a pass |
| `checkpoint` | Interval, URI prefix, fingerprint fields | Resume after preemption (P-4.4) |
| `inputs` | Each dataset's `gs://` URI, **SHA-256**, data-rights record ID, data-use-ledger entry. **A partner dataset is named by its registry code only;** the rest comes from the private list (A-101). At most 7 dataset prefixes per job | Wrong or unpermitted input can't be used. A downscoped token allows at most 10 access rules, and 3 are needed for outputs and checkpoints (A-067) |
| `seeds` | The job seed, and the rule deriving task seeds | Reproducibility; retries reuse seeds |
| `outputs` | Expected files, and the write-once prefix `results/<job_id>/` | Integrity |
| `resource_gate` | The pilot measurement it was sized from (runtime/task, memory, failure rate) | Honest cost estimate |
| `max_estimated_cost_usd` | **Submission ceiling** on the expected cost E | Refused before launch if E exceeds it |
| `max_cost_usd_hard` | **Hard ceiling** on the worst-case cost W, and on accrued cost while running | Refused before launch if W exceeds it, or if N_vm machines could reach it before the deadline (A-102); cancelled by the watchdog if accrued cost reaches it |
| `max_wall_clock` | Deadline, counted from submission | Cancelled by the watchdog when it passes |
| `boot_allowance`, `vm_overhead` | Per-attempt VM start-up time (default 6 min); idle and shutdown overhead (default 10%) | Part of E |
| `tasks_per_vm` | **Must be 1:** one task per VM, on a machine sized for one task | Packing is never assumed. Batch treats its tasks-per-VM setting as a maximum, not a promise (A-062) |
| `disks` | Boot disk, and at most one **new** persistent disk created for the job, with sizes. **Attaching an existing disk is refused** (A-068) | Priced in W. Batch documents that new disks are deleted with their VM; it promises nothing for existing ones |
| `resources` | **Allowlist only (A-062):** a CPU machine type from the approved list, a boot disk, and at most one persistent disk within a size cap. **Prohibited:** GPUs, TPUs, local SSDs, external storage volumes (Filestore, NFS, mounted buckets), external IPs, reservations and custom instance templates | Every resource a job can create has a price in W. The coordinator renders the Batch specification itself from the validated schema and never accepts raw Batch JSON |
| `max_output_bytes`, `max_checkpoint_bytes` | Upper bounds on results and checkpoints | Storage in W, for the retention period |
| `max_objects`, `max_class_a_ops`, `max_class_b_ops` | Upper bounds on objects created and on storage requests, **retries and checkpoints included** (A-068) | Request charges in W. The storage wrapper counts requests and stops the task at the limit |
| `max_log_bytes` | Upper bound on log volume, Batch's agent logs included; each attempt's log wrapper cuts at its share of it (A-103) | Logging in W |
| `network` | No external IP (Private Google Access); declared region only | Makes internet egress impossible and inter-region egress zero |
| `approval` | `none` (below the threshold) or `human` | Protects the credit balance |
| `labels` | `job_id`, `tier`, `ledger_claim` | Cost attribution in the billing export |

**Submission: the local runner, then the coordinator (A-055).** The runner checks what only the local machine can (a clean tree, HEAD pushed) and sends the job definition to `strathe-coordinator`. The coordinator repeats every other check server-side and is the only principal allowed to create Batch jobs. Together they refuse, with the reason, unless:
1. **The schema validates.**
2. **The clean-revision rule holds.**
3. **The image digest exists,** its labels match, and T1 passed it (A-103). For this, `sa-ci-submit` and the coordinators may read the registry `strathe`, by a grant on that one repository and not on the project. It holds code and no data. Cloud Run's own service agent of `strathe-studies` has the same right on it (A-107), because Cloud Run takes an image from another project only if its agent may read it there (Google's pages on deploying and on the registry's access control, read 31 Dec 2026 and 1 Jan 2027).
4. **Every input's SHA-256 is recorded,** and every input's data-rights record permits **cloud processing and storage** in the declared region.
5. **Cost: E, W and the contingency (A-048, rebuilt by A-055).** Every price is the on-demand list price for the declared region, from the dated table `jobs/prices.yaml` (**at most 30 days old, A-076**), even for Spot (Spot prices move and preempted work is re-run).
   - **E, the expected cost** = (task_count + 1) × (pilot runtime per task × 1.5 safety factor + boot_allowance) × price × (1 + vm_overhead), plus storage and egress. Check: E ≤ `max_estimated_cost_usd`. This is a **submission** ceiling and a forecast. It stops nothing once the job runs. The one more is the finalization, counted as one more task (A-101). That stays so with A-106: for a job with many files it is a little too low, and E is only a forecast.
   - **W, the reserved worst case, built from every resource the job can create:**
     - **VMs (A-062):** N_vm = min(`task_count`, `parallelism`) VMs can exist at once, because the schema forces one task per VM. Each can live at most T_life = `max_wall_clock` + L_watch: the deadline plus the watchdog's **measured** cancellation latency (below).
       - The VM term is N_vm × T_life × price_vm, where price_vm is the **whole machine** (vCPU and memory), not a per-vCPU rate.
       - v8 used ⌈parallelism / tasks_per_vm⌉, which assumed Batch packs VMs to the maximum. Batch's documentation defines its VM limit from the task count and the tasks-per-VM setting, and treats that setting as a maximum, so packing isn't guaranteed.
       - The bound is checked against what Batch actually creates, including while preempted VMs are replaced (P-0.13). If more VMs than N_vm are ever observed, W is multiplied by the observed excess with a margin until the cause is found.
     - **Why VM lifetime, not task time:** a VM is billed while it boots, idles between tasks, waits for stragglers and shuts down, not only while a task runs. Batch's `maxRunDuration` limits each task attempt and `maxRetryCount` (0–10) limits retries. Those bound *tasks*; on their own they are not a dollar cap. v7.2's W counted task time and so understated what a job can cost.
     - **Disks:** boot disk plus any new persistent disk: size × disk price × N_vm × T_life.
       - **This is a bound only if every disk is really gone by then (A-068).** Persistent disks are billed until the disk itself is deleted, attached or not. So L_watch is measured to the deletion of the last **disk**, only new disks are allowed, P-0.13 checks each created VM's `autoDelete` setting, and the watchdog sweeps for orphans (below).
       - The review asked for `autoDelete: true` in the job definition. Batch's job format, as far as its documentation shows, has no such field, so the rule is enforced by allowing new disks only and by checking what Batch actually created.
     - **Nothing else is possible:** the allowlist prohibits every other resource type, so W has no missing term (A-062).
     - **Logging:** `max_log_bytes` × the ingestion price. Batch agent logs are included in the volume measured by the pilot.
     - **Storage requests (A-068):** `max_class_a_ops` × the Class A price + `max_class_b_ops` × the Class B price. Many small files can cost more in requests than in bytes.
     - **Archive export (A-069):** `max_output_bytes` × the internet-egress price, for one download to the archive drive, plus the reads.
     - **The archive's cloud copy (A-102):** the export also makes a second copy in `strathe-store`, reads it back and compares it (§2d). For the bytes of that copy, which are `max_output_bytes` and what the encryption of restricted results adds, W counts:
       - the internet-egress price, for this second download;
       - Archive storage's retrieval price, for one retrieval;
       - Archive storage's price for 365 days, the least that Google charges (§2d). The copy lasts only as long as the credit (A-090), which is shorter.
       - **Its requests:** for each of the `max_objects` objects, every request that writing, reading back and comparing it makes, at Archive storage's request prices, which are higher than those of the results bucket.
       - The price table has entries for all this, for the archive's region where Google prices by region. Without one of them the job is refused (A-076).
       - **Illustration:** for 10 GiB of results about $1.85, and the requests, at Google's prices of 27 Dec 2026 ($0.12 per GiB downloaded, $0.05 per GiB retrieved, about $0.0012 per GiB-month). Appendix A's example of W ends with the first download.
     - **Log retention (A-068):** log buckets keep logs for 30 days, which the ingestion price includes. Longer retention is not used: logs worth keeping are exported with the results. A declared exception is priced per GiB-month.
     - **Storage:** (`max_output_bytes` × the results retention period + `max_checkpoint_bytes` × (30 days + any soft-delete period)) × storage price. Results are retained, so their storage is paid for months, not hours.
     - **Network:** zero for the job's VMs by construction (no external IP; one region). The only internet egress is the archive's two downloads, priced above.
     - **Shared overhead** (Cloud Build, Artifact Registry, Firestore, Cloud Run, Cloud Scheduler, baseline logging, and, in a job's storage requests, the pages of a listing that holds other jobs' objects and requests repeated after an error, A-104) isn't per job: no single job causes the first, and no definition bounds the second. It is reserved as a fixed line in the allowance (decision #17). So is the sample that the archive restores from the cloud copy every three months (§2d), because no single job causes it (A-102).
     - Check: W ≤ `max_cost_usd_hard`.
     - **Second check (A-102):** `max_cost_usd_hard` > N_vm × `max_wall_clock` × (machine + disks) × (1 + `vm_overhead`), with the prices per hour of the whole machine and of its disks. If not, the coordinator refuses the job and says how high the ceiling must be.
       - **Why:** the watchdog's accrued cost holds the factor 1 + `vm_overhead`, and W doesn't. So a ceiling equal to W could stop a healthy long job before its deadline. At most N_vm VMs run at once, so with this check their accrued cost can't reach the ceiling before the deadline.
       - This check changes neither W nor what a job takes from the allowance. W already prices every VM for the whole time, so the overhead wouldn't make it a truer bound.
     - **Prices can't go stale unnoticed (A-076).** W is only as good as its price table, and the dollar figures in this plan are illustrations.
       - Every entry records its SKU, region, price and the date it was checked. `scripts/refresh_prices.py` compares the table with Google's published price list and opens a reviewed PR if anything differs.
       - The coordinator **refuses a T2/T3 job if the table is more than 30 days old**, if a resource the job uses has no entry, or if the entry is for another region.
       - The table is refreshed before each large study, whatever its age. A price rise re-computes W for every open reservation.
       - A reconciliation that finds a unit price different from the table's is a defect in the table (§12).
   - **What W is, stated exactly:** an upper bound on the job's charges **provided the watchdog cancels it within L_watch** of its deadline or ceiling. It is **not** an instantaneous cap: spending continues between the watchdog's polls and while cancellation propagates, and W includes that measured time.
   - **Protections, automatic versus human (A-062).** v8 said a contingency reserve bounds the loss from a watchdog outage. It does, but only if someone answers the alert. The automatic layers are now separated from that:
     - **Automatic, inside every task:** a deadline guard. Each task knows the job's deadline. It checks it before starting work and at every checkpoint, and exits with a code Batch never retries. After the deadline, every attempt ends within seconds, whether or not the watchdog runs.
     - **Automatic, in Batch:** each attempt's `maxRunDuration`, the retry limit, and Batch's own limit on how long a job may run (14 days in its current documentation).
     - **Automatic, in the coordinator:** it refuses new reservations while the watchdog's heartbeat, which it reads in Firestore (A-103), is stale, so an outage can only involve jobs already running.
     - **Automatic, by quota:** the regional CPU quota caps the **spend rate** at r_max = ⌊quota vCPUs / vCPUs per VM⌋ × (whole-machine price + disk price), using the most expensive approved machine type.
     - **Human:** the watchdog's heartbeat alert, the accrued-cost check and cancellation of orphaned jobs all need the watchdog or you. If both the in-task guard and the watchdog fail at once, the exposure is r_max × min(T_response, 14 days).
       - Example: a 32-vCPU quota at an illustrative $0.20/h per 4-vCPU VM, plus boot disks, gives r_max ≈ $1.62/h. That is about $39 over a 24-hour response, but about **$545 over 14 days** if nobody responds.
       - So the contingency reserve r_max × T_response protects only if you actually respond within T_response. If you can't commit to that, the automatic answer is the kill switch (decision #22) or a lower quota.
   - **The deadline:** `max_wall_clock` covers the planned duration, ⌈task_count / parallelism⌉ × (pilot runtime per task + boot) and one more round for the finalization (A-101), T_fin + boot, with a 1.5 margin on both, and 15 minutes more (A-106). It isn't set to the all-retries worst case, which would make W needlessly large; a job that needs every retry is cancelled and re-sized.
     - **T_fin, the finalization's own time (A-106)** = the larger of the pilot's runtime per task and (reads × 0.1 s + `max_output_bytes` / 50 MB per second), where reads = 2 + `task_count` × (output files per task + 3). It reads `definition.json` and the facts, and for each task `COMPLETE.json`, every committed file and an attempt's two records, one after another.
       - **0.1 s and 50 MB per second are our assumptions,** meant to be on the safe side. The first real job measures both. If the real job is slower, an amendment corrects them before the next one.
       - **More attempts than one for each task** aren't in the reads. Each adds two, and the 1.5 margin covers one more for every task.
     - **The 15 minutes** are three timers of 5 minutes: the watchdog sees that the job has ended, a later run sees that its VMs and disks are gone, and the coordinator is woken. They are outside the 1.5 margin. For a short job that margin is less than 15 minutes.
     - **Examples:** 1,000 tasks with 5 files and 2 GiB in all have 8,002 reads, so T_fin = 800 s + 43 s, about 14 minutes. 100,000 tasks with one file and 100 GiB have 400,002, so about 12 hours: such a job needs fewer and larger tasks.
6. **Approval, if needed:** a job above the approval threshold (decision #17) needs human approval (the next section explains how that is enforced).
7. **Quota and concurrency:** the requested parallelism fits the project's regional CPU quota.
8. **The atomic reservation (A-055).** v7.2 checked the allowance by reading the spend records and then creating a new one. Two submissions at the same moment could both read the same remaining balance, both fit, and both start. Create-only writes protect each record, not the sum, so neither the allowance nor the concurrent-job limit was really hard.
   - **One Firestore transaction** now does it. The coordinator reads the allowance document, then checks:
     - committed + contingency + W_new + what open incidents will cost until the new job's deadline plus L_watch (A-104) ≤ allowance;
     - running + reserved slots < `max_concurrent_jobs`.

     It then writes the reservation (W, the slot, a lease expiry, and the job's facts below), the new committed total and the slot count together. Firestore transactions are serializable: a concurrent transaction on the same document retries or fails, so two jobs can't both take the last of the allowance.
   - **The reservation keeps the job's facts (A-101):** the definition's SHA-256, the machine, the disks, `vm_overhead`, `max_cost_usd_hard`, and the runner account leased to the job (A-067). Two things follow:
     - a definition that was changed after the reservation is refused, even if its W is the same. Before, another image, argument or retry count could have used it;
     - the watchdog works out a job's accrued cost from the reservation and the price table, and needs no other source.
   - **Only after the commit** does the coordinator create the Batch job. Then it records the job UID on the reservation.
     - **A deterministic job name (A-061):** the Batch job ID is `rsv-<reservation_id>`, where the reservation ID is generated inside the transaction. Creating a job whose ID already exists fails with "already exists", so submission is **idempotent**: a retry can never create a second job, and it fetches the first job's UID instead.
   - **Release:**
     - if submission fails, a second transaction releases the reservation;
     - **a reservation with no job UID by the end of its lease (10 minutes) is reconciled, never simply released (A-061).** v8 released it. But Batch may have created the job even though the coordinator lost the response or crashed before saving the UID, and the released allowance could then be spent twice while the job still ran. Now the watchdog:
       1. marks the reservation `RECOVERING`, so the coordinator will never create a job for it again;
       2. looks up `rsv-<reservation_id>` in Batch. **If the job exists,** it records the UID and keeps the reservation. **If the lookup itself fails,** it does nothing and retries (fail closed);
       3. if there is no such job, waits a grace period longer than the longest API request timeout, then looks again. **Only a second confirmed absence releases the reservation.**
       4. If a job with that name ever appears later, it is cancelled as unregistered and recorded as an incident. Its cost isn't lost: it is part of the project's total in the billing export, so the daily check below finds it as unattributed and charges it to the allowance (A-101, A-104). The incident itself is never charged, and doesn't stop reservations as a resource without a price does;
     - when a job and its finalization have ended (A-101), its slot is released. Its W stays committed until its actual cost is known, when reconciliation replaces W, again in a transaction. Actual > W is a defect (§12).
   - **Actual cost, attributed per service (A-062).** Batch job labels in the billing export do not cover Cloud Logging, Cloud Storage and some network charges, so v8's label-only reconciliation would miss them. Now:
     - **VMs and disks:** from the billing export, by Batch job label.
     - **Storage:** metered from the job's own manifest (bytes × retention × price) and its counted Class A and Class B requests (A-068).
     - **Logging:** from Cloud Logging's per-log ingestion metric, filtered by the job's labels.
     - **Network:** the only expected egress is the archive export, matched to its receipts (§2d). Any other egress charge in the project's export is an incident.
     - **The archive's cloud copy (A-103):** metered from the listing of the job's folder, its bytes and its objects, for every job, with a manifest or without one, with the same terms as in W (A-102). Otherwise that money would return to the allowance although it is spent. It is billed to `strathe-store`, so the daily check below and P-0.13 (e), which compare one compute project's total, leave it out of that project's jobs.
     - **Where it is kept (A-101):** the coordinator creates `strathe-results/ledger/actual/<job_id>.json` (create-only) when it reconciles the job: the cost per service, the total, W, and the time the export was read. The manifest exists before the bill does and is never changed, so its `cost.actual_usd` may be `null`, and it is still complete for P-4.7. Charges that arrive later are found by the daily check below (A-104).
     - **The export is read-only to the coordinators (A-101):** `roles/bigquery.dataViewer` on its one dataset, and `roles/bigquery.jobUser` in their project to run the query.
     - **What the export costs (A-101; Google's pages on the billing export and on BigQuery prices, read 27 Dec 2026):** turning it on and loading the data are free. Storage is free up to 10 GiB, then about $0.023 per GiB-month in `us-central1`. Queries are free up to 1 TiB a month, then $6.25 per TiB, and each counts at least 10 MB per table. So it costs nothing while the export stays below 10 GiB and the queries below 1 TiB a month; anything above comes out of the shared overhead.
     - **It is turned on before the first job (A-101).** A dataset in a single region such as `us-central1` gets no earlier data, so the cost of a job that ran before it would be missing.
     - **Project-level check:** at least daily (A-104), the project's total cost from the billing export (every service) must equal the sum of attributed job costs plus the shared-overhead line. The unattributed remainder is charged to the allowance. If it exceeds 10% of the total or $5, it is investigated before new studies are reserved. So nothing can stay outside the allowance, even if it can't be tied to one job.
       - **The attributed job costs are the totals in `ledger/actual/`, not the export's rows by label (A-104).** They are as they were when each job was reconciled, and that file never changes. So a charge that Google adds later is in the remainder, however late it comes. The part billed to `strathe-store` isn't counted here, because the check compares one compute project.
       - **What the allowance already holds isn't charged again (A-104).** The check also takes off what was charged for resources under `incidents/`, and the export's rows with the label of a job whose reservation is still open, because its W covers them. A resource under `incidents/` that carries the label of such a job is taken off once, with those rows, and not again by what was charged for it. What such a job costs without a label stays in the remainder until it is reconciled, which is the safe side.
       - **Each job is taken off once (A-104):** by its rows in the export while its reservation is open, and by its total in `ledger/actual/` once it is closed, never by both. So the check reads the reservations, the incidents and the budget document in one transaction, and the reservation decides.
       - **The remainder is one amount in the budget document (A-104).** Each check sets it anew and doesn't add to it. It is never below zero.
   - **Only the coordinators' service accounts and `sa-watchdog` can write the budget documents (A-101).** Nobody else can, you included; the allowance changes only through a reviewed change to the coordinator's configuration.
     - **What Google enforces, and what it doesn't:** the finest level that Google's pages show for access to Firestore is a whole database, not a document (read 27 Dec 2026). So that `sa-watchdog` only settles and releases, and never reserves, is a rule of its code, which the tests check. It isn't a permission.
   - **The audit copy:** the coordinator also creates `strathe-results/ledger/spend/<job_id>.json` (create-only), holding E, W, the deadline, L_watch, the approval record if any, and the Batch job UID.

**Tasks: idempotent, seeded, retry-safe.**
- **Seeds:** each task's seed is derived from (job seed, task index) with the counter-based scheme of 6C, **never** from the attempt number. A retried task therefore recomputes exactly what it would have the first time.
  - **The rule `philox-6c`, exactly (A-100).** 6C's seven fields are (job seed, task index, `"task_seed"`, 0, 0, 0, 0). They are written as a JSON array without spaces, in ASCII only, with whole numbers and strings and never floats: `[7,0,"task_seed",0,0,0,0]`. The key is the first 16 bytes of that text's SHA-256, read as one big-endian number and given to `numpy.random.Philox(key=...)`. The task seed is the first value of its `random_raw()`, a whole number from 0 to 2^64 − 1.
  - **Test values:** job seed 7 gives 14934529476159751829 for task 0 and 5183723472611559397 for task 1.
  - This fixes the encoding for task seeds only. The encoding of 6C's other keys is fixed when 6C is built.
- **Attempt-specific staging (A-049).** Each attempt writes only under its own new prefix, `results/<job_id>/tasks/<index>/attempts/<attempt_id>/`, where attempt_id is the attempt's UTC start time plus a random UUID, generated when the attempt starts.
  - Seeds don't depend on the attempt, so a deterministic task writes the same bytes in any attempt. Only the folder name differs.
  - **Why:** v7.1 wrote outputs straight into the task folder with create-only writes. Suppose a task wrote three files and then crashed before its manifest. The retry would try to create the same three objects, the precondition would refuse, and the runner can't delete them. A deterministic task would fail for good.
- **The commit point.** When the outputs are complete, the attempt computes the SHA-256 of every file, then creates `results/<job_id>/tasks/<index>/COMPLETE.json` with `ifGenerationMatch=0`. It names the attempt_id and lists every file with its checksum. Creating this one object is the task's atomic commit. A task without it is incomplete, whatever files exist.
- **Retry after a crash before the commit:** the crashed attempt's files stay in their own prefix, unreferenced. The retry writes into a new prefix, can't collide, and commits.
- **Retry after the commit:** an attempt that finds `COMPLETE.json` verifies the referenced files' checksums and exits successfully without recomputing.
- **Two live attempts** (rare, e.g. a VM that kept running after Batch gave up on it): whichever creates `COMPLETE.json` first wins. The other's create fails, and it compares its own checksums with the committed ones. For a deterministic task they must match; a mismatch is a determinism failure (P-4.6), recorded and investigated.
- **Orphaned attempts** are ignored by aggregation and listed in the job manifest. They are deleted only after the retention period, by a human-run cleanup under a separate delete-capable account, and only if no `COMPLETE.json` references them.
- **Atomic, write-once objects:** every object, outputs, commit records, manifests and spend records, is created with `ifGenerationMatch=0` (create only, never overwrite).
- **Checkpoints, versioned and immutable (A-049):**
  - Each checkpoint is `checkpoints/<job_id>/tasks/<index>/seq-<n>-<attempt_id>.ckpt` with a `.sha256` sidecar, both create-only.
  - n increases monotonically across attempts: a new attempt starts at the highest existing n plus 1, and a collision on create just takes the next n.
  - **Resume** takes the highest n whose checksum and P-4.4 fingerprint verify. A corrupt latest checkpoint falls back to the previous one.
  - No "latest" pointer is ever overwritten. Lifecycle rules delete checkpoints after 30 days; runners cannot delete them.
- **Finalization:** an aggregation task verifies every `COMPLETE.json` and its files, then creates the **job manifest**, create-only.
  - **Where it runs (A-101):** in a second Batch job, `fin-<reservation_id>`, because a Batch job has only one task group (Google's reference for Batch jobs, read 27 Dec 2026). It has one VM with the same machine, disks and runner account, and it belongs to the same reservation.
  - **How long it may run (A-106):** each of its attempts has `max_wall_clock` as Batch's time limit, not `timeout_per_task`, because its work grows with the number of tasks and files. Its own deadline guard still ends it at the job's deadline, and W prices all N_vm VMs until then, so W covers it.
  - **When, and who starts it:** once Batch reports the first job as ended and all its VMs **and disks** are gone, the watchdog writes that moment into the reservation. Only after reading it does the coordinator create `fin-<reservation_id>`, and only until the **same** deadline. **Cloud Scheduler wakes the coordinator every 5 minutes for this (A-103, below).** When the finalization's own VM and disks are gone, the watchdog records that too. The slot stays taken until the finalization has ended, and the account leased until that second record exists and the last token has expired. If no finalization can start any more, the first record is enough for both.
  - **So it is part of W already, without a new term:** at every moment at most N_vm VMs exist, each with one set of disks, and none after T_life. The watchdog treats both as one job: their accrued costs are added up, and the deadline and the ceiling hold for the sum.
  - **It needs time before the deadline:** the planned duration counts one more round for it, with its own time T_fin, and 15 minutes more (A-106; "The deadline" above). If there still isn't enough, there is no manifest but the record below, and the result isn't citable. It never costs more than W.
  - **Its requests, objects and logs count towards the same job's limits** (`max_class_a_ops`, `max_class_b_ops`, `max_objects`, `max_log_bytes`), so W covers them as well.
  - **Who wakes the coordinator (A-103).** It is a service that only answers calls, so without a call nobody would start the finalization, write the record below or settle the cost. In each compute project, Cloud Scheduler calls one address of it every 5 minutes.
    - **The timer has an account of its own,** `sa-coordinator-timer`, whose one right is to call that address. The right has a condition on the path (`request.path`; Google's page on Cloud Run's access control, read 27 Dec 2026), and the coordinator checks the caller and the path again.
    - **The call takes no input,** and each step can be repeated. So a call too many does nothing, and a call that is missing is made up for by the next one.
    - **What it costs:** with the watchdog's two there are four timers. Google gives three free for each billing account, and the fourth costs $0.10 for 31 days (<https://cloud.google.com/scheduler/pricing>, read 27 Dec 2026). It comes out of the shared overhead.
  - **What the coordinator puts into the job's folder (A-103),** each file create-only: the merged definition before the Batch job is created, and for the finalization the facts that the bucket can't show, Batch's record of the attempts among them, and the exported logs: at most two files, each holding the entries of one Batch job only.
    - **The job's log** is exported at the finalization, or, for a job that ended without a finalization, before its `NO_MANIFEST.json` is written, because it is the log that explains the failure. The manifest needs it.
    - **The finalization's log** is exported after the finalization's end, because a finalization is a Batch job of its own. It can't be in the manifest that the finalization writes, so it is named in the archive's receipt (§2d) and counted in the actual cost. The reservation isn't closed until it is exported, or until it is recorded that it can't be, and the archive adds what arrives after its first export.
    - **The limits:** they keep back each file that A-103 names, with its object, its request and an upper bound on its bytes, so W covers them. The log limit holds for what is written, because Google charges for that: a fixed part of `max_log_bytes` is kept back for the finalization and one for Batch's agent, as the pilot measures it; the rest is divided among the attempts, like the job's other limits, and each attempt's wrapper cuts at its own share. So both logs together stay within `max_log_bytes`. The export stops at the limit too, and a file that was cut says so.
    - **Which log entries it may read:** only those of a log view that holds Batch's two logs, `batch_task_logs` and `batch_agent_logs`, in its own project (`roles/logging.viewAccessor` on that view). If Google allows no view of ours on the bucket `_Default`, Batch's logs get a log bucket of their own.
    - **What is a rule of our code and not a right:** that it reads only the entries of the job it finalizes and of that job's finalization, or of a job that ended without a finalization, by a fixed filter on each one's `job_uid`, because a view's filter can't change with the job; and that it creates only those two log files in that job's folder, each once, because Google's conditions can't say "the folder of this job", and the coordinators must be able to create below `results/` for every job. Tests check both. (Google's pages on log views, on Batch's logs and on the attributes of conditions, read 27 Dec 2026.)
    - **It can't overwrite either file,** because it may delete nothing.
    - **In `strathe-studies` a log may hold what came from partner data.** So both files stay in the results bucket under the job's data-rights records, and nothing from them goes into Git.
  - **No job ends without a record (A-101).** If a job has no manifest once no finalization can start any more, the coordinator creates `results/<job_id>/NO_MANIFEST.json`, create-only, in the results bucket it chose for the job.
    - **What it says:** the `outcome` (`cancelled`, `failed` or `out of time`) and its reason, the definition's SHA-256, the times, which tasks were committed, E and W. The actual cost comes about a day later, so the record gives only its address, `ledger/actual/<job_id>.json`.
    - **When:** only after the watchdog has recorded that all VMs and disks are gone and no finalization can start any more. Before that, a late attempt could still commit, and the record would be wrong.
    - **A job that was cancelled after its manifest gets this record too (A-102),** with the outcome `cancelled`: whenever `cancellations/` holds a cancellation of the job that its manifest doesn't name. Otherwise the job's folder would look citable. The manifest is never changed.
    - **The reservation isn't closed** until the job has a manifest or this record, and in the case above until it has this record (A-102); and once a finalization has run, until its log is exported or it is recorded that it can't be (A-103). A reservation for which Batch never had a job needs neither.
    - **A job with this record is never citable,** even if a manifest exists too.
    - **Its cost is in W, without a new term or VM:** the job's limits keep back the requests of one more run of the finalization, which is more than the record needs. **It can stand beside `manifest.json`, so it is one more object (A-102):** each job's limits also keep back that object in `max_objects`, and in `max_output_bytes` an upper bound on its size, worked out from the definition as for `manifest.json`. Its requests are among those already kept back.

**The job manifest (`results/<job_id>/manifest.json`), required fields:**
- **Code:** git SHA, image digest, job-definition SHA-256, `uv.lock` SHA-256.
- **Data:** the SHA-256 of every input, data-rights record IDs, data-use-ledger entries updated by this job.
- **Machine:** machine type, series, the CPU model read from `/proc/cpuinfo`, region, provisioning model, thread settings.
- **Randomness:** seeds (job and per task).
- **Execution:** start and end times, per-task attempt history (attempt IDs, exit codes, preemptions, retries, which attempt was committed, orphaned attempts), and any watchdog cancellation with its reason.
  - **An attempt's ending may be unknown (A-103).** An attempt whose VM vanished leaves no record of its end. Then it comes from Batch's list, by the number that Batch gave the attempt, and the manifest says for each ending whether it is the attempt's own or Batch's. If the list doesn't fit what the job's files show, the manifest says that the ending is unknown. The results stay citable, because they are checked by their own SHA-256s, and Batch's list has no part in that. **Limit:** Batch's list may lack an entry without anybody noticing, and then an ending can be wrong. It never changes a result.
- **Approval:** for `strathe-studies` jobs, the approving account, the time and the Cloud Build ID.
- **Outputs:** the SHA-256 of every output file.
- **Logs:** the exported Cloud Logging file's URI and SHA-256.
- **Cost:** E, W, W_wall, the deadline, the cost accrued at the end (from Batch's task records), and the actual cost per service if it is known by then. Otherwise it is `null`, and the cost is in `ledger/actual/<job_id>.json` (A-101).

A result is citable only when the manifest is complete (P-4.7).

**The Free Trial's limits (A-087).** While on the trial, quota increases and GPUs aren't available, so the regional CPU quota is whatever Google grants by default, which it doesn't publish. The 32-vCPU figures in this plan are illustrations; the first cloud job measures the real quota. $300 is roughly 7,500 vCPU-hours at an illustrative $0.04 each. **Under A-090 nothing runs beyond the credit,** so large T2 studies (P-2.6, P-2.12, P-2.14) are sized to what remains of it: P-2.12's pilot (decision #19) measures the cost first, and the preregistered smaller sizes apply if the credit can't cover the full ones. Work the credit can't pay for runs locally, as development evidence, or waits.

**Cost and safety controls.** Real protection comes from limits that **physically** stop spending. Billing alerts don't, and neither do quotas on their own: a CPU quota caps how many VMs run **at once**, not how many VM-hours accumulate.

| Control | Mechanism | What it limits | Hard or soft |
|---|---|---|---|
| **Two projects** | `strathe-ci` (T1 builds and small jobs) and `strathe-studies` (T2/T3) | Blast radius | Separation |
| **Single submission path** | Only the coordinators' service accounts can create Batch jobs | Jobs that skip the checks | **Hard (IAM)** |
| **Regional CPU quotas** | Set low per project (e.g. 32 vCPU in `strathe-ci`, sized to decision #17 in `strathe-studies`) | **Spend rate**, unconditionally | **Hard**; bounds exposure even when everything else fails |
| **Per-job worst case W** | Every resource priced over the VM lifetime (deadline + measured L_watch); W ≤ `max_cost_usd_hard` at submission | Total charges per job | **Hard, conditional on the watchdog's measured latency** |
| **Deadline and accrued-cost watchdog** | Below | Wall-clock time and accrued spend per job; unregistered jobs; expired leases | Hard within L_watch while it runs; alerted if it stops |
| **Allowance** (trial-lifetime while on the Free Trial, monthly afterwards; A-056) | Atomic reservation of W in one Firestore transaction | Cumulative spending | **Hard** at submission |
| **In-task deadline guard** | Every task checks the job's deadline before starting and at each checkpoint, and exits with a non-retryable code after it | Wall-clock time, without the watchdog | **Hard, automatic** |
| **Heartbeat gate** | The coordinator refuses new reservations while the watchdog's heartbeat is stale | New exposure during an outage | **Hard, automatic** |
| **Contingency reserve** | r_max × T_response held back from the allowance | Exposure during an outage **you answer within T_response** | Accounting; depends on a person |
| **Concurrent jobs** | Slots reserved in the same transaction; the watchdog cancels any excess | Spending rate | **Hard** |
| **Human approval** | Cloud Build's approval gate on the studies trigger (below) | Who can launch large work | **Hard** (IAM plus your 2-step sign-in) |
| **Budgets** | Cloud Billing budgets with alerts at 50%, 90% and 100% per project | Nothing | **Soft:** alerts only; they do not stop spending |
| **Billing kill switch** (optional, decision #22) | A budget at 100% of the allowance publishes to Pub/Sub; a function disables billing on the compute projects | Everything in those projects | Hard but delayed (budget data lag by hours) and blunt |

**The watchdog (A-048).** It enforces what Batch alone does not.
- **What it is:** a Cloud Run job, `strathe-watchdog`, started every 5 minutes by Cloud Scheduler in each compute project. It runs as `sa-watchdog`, whose permissions are listed in the identity table below, and nothing else.
  - **The timer has an account of its own (A-107),** `sa-watchdog-timer`, whose one right is to start this job in its own project: `roles/run.invoker`, given on the job and not on the project. That role can't start the job with other settings, for which Google has a permission of its own, `run.jobs.runWithOverrides` (Google's page on Cloud Run's roles, read 1 Jan 2027). So the timer can't set the test ceiling below either.
- **For every running job, it:**
  1. **cancels it at its deadline** (`max_wall_clock` after submission);
  2. **computes the accrued cost** from Batch's task-attempt records (each attempt's VM time × on-demand price × (1 + vm_overhead)), and **cancels the job once it reaches `max_cost_usd_hard`**. This catches a wrong W, such as more VMs at once than N_vm. A job that keeps to N_vm VMs, a boot loop included, meets its deadline first (A-102).
     - **It also keeps a list of the job's VMs that it has seen, under `vms/` in Firestore (A-104):** Google's ID of each, its type and disks, its price per hour, when it was created and when it was last seen. Batch's records can lack an attempt, and a VM that is gone can't be listed any more. At every moment the larger number counts, the attempts or the VMs.
     - **One setting, for P-0.10 only (A-102):** the watchdog of `strathe-ci` can be given the name of one test job and a lower ceiling for it. Without it P-0.10 couldn't show a cancellation by cost, because a job with a tiny ceiling of its own is refused. The lower of the two ceilings counts, so the setting can only cancel earlier. The watchdog refuses it for `strathe-studies`;
  3. **cancels any job without a valid reservation**, i.e. one created around the coordinator. IAM already prevents that; this is defence in depth;
  4. **cancels the newest jobs** if the project exceeds `max_concurrent_jobs`;
  5. **reconciles reservations whose lease expired** without a job UID against Batch by their deterministic job name, and releases them only after two confirmed absences (A-061).
- **It also sweeps for forgotten resources (A-068).** On every run it lists the disks, snapshots, VMs and reserved IP addresses in the compute projects.
  - Anything that no live reservation accounts for, and that is more than an hour old, raises an alert, and its cost is charged to the allowance until it is gone.
    - **Who charges it (A-101):** `sa-watchdog` can't, so it records the resource under `incidents/` in Firestore: what it is, when it was created, its price per hour, and when it was gone. Before the coordinator accepts any reservation, the same transaction adds the cost to the committed total and saves in the record until when it has charged. The first charge counts from the resource's creation, each later one only from the last charge, and the last one ends when the resource was gone. So no hour is charged twice. If its job's own cost covers part of that time, that part is counted there too, which is the safe side.
    - **What it will still cost is kept back (A-104).** A resource that isn't gone goes on costing while the next job runs. So each new reservation also keeps back, for every record of a resource that isn't gone, its price per hour × the time until the new job's deadline plus L_watch. The coordinator refuses the job if the allowance doesn't hold that too. It is released with the job's reservation; what the resource really cost is charged by then or by the next reservation. Two open reservations both keep it back, which is the safe side. The job isn't refused because of the record itself: a forgotten disk of a few cents would stop all work.
    - **A resource without a price in the table** stops new reservations until a person has given its price per hour. It is given in the coordinator's configuration, by a reviewed change, under Google's own ID of the resource. The coordinator then charges it like any other.
  - An **unattached disk carrying a job label** is deleted automatically. Nothing authoritative ever lives only on a VM disk, because results count only once they are committed to Cloud Storage. Anything else is left for you to decide.
  - Without the sweep, a forgotten 500 GB disk would cost about $20 a month at an illustrative $0.04 per GB-month, with no job running.
- **Every cancellation** is recorded with its reason under `cancellations/` in Firestore, and written into the job manifest, or into `NO_MANIFEST.json` if the job has none, because after the deadline no finalization can run (A-101), or if its manifest was written before the cancellation (A-102). A cancelled job is never citable.
- **Its latency is measured, not assumed (A-055).**
  - L_watch = the poll interval (5 minutes) + the time for Batch to accept the cancellation + the time until every VM and disk of the job is gone.
  - P-0.10 measures it over at least 20 cancellations in `strathe-ci`, and W uses 1.5 × the largest observed value. Until it has been measured, W uses 30 minutes.
  - So the watchdog bounds the **overshoot** past a deadline or ceiling. It is never described as an instantaneous cap.
- **If the watchdog itself fails:** it writes a heartbeat metric, and Cloud Monitoring alerts when the heartbeat is missing for 15 minutes. **It writes the same heartbeat to Firestore (A-103),** because the coordinator may read no metrics, but has to refuse on a stale heartbeat. Both accounts already use Firestore, so this needs no new right. **It is stale after 15 minutes, as for the alert (A-103).** One that is missing, or from the future, is stale too. The watchdog writes it with Firestore's server time, not with its own clock, and the coordinator compares it with the server's time of the read, in the reservation's transaction. So a time in the future can only mean a broken or changed record, and refusing it is right. While it is down, W still bounds each job (Batch's own timeouts and retry limits), and the monthly allowance bounds how many jobs can be open.
- **Reconciliation:** when the billing export arrives, actual cost is compared with E and W. Actual > W means the bound itself is wrong; it is investigated before another job of that type runs (§12).
- **The kill switch (decision #22, built under A-090)** is a last resort. It unlinks billing from **every** project on the account, `strathe-store` included, so no project is safe from it, and putting the working buckets in a separate project would protect nothing. **So the working buckets stay in the compute projects (A-091)** (Storage and integrity, below), and `strathe-store` holds only the archive (§2d). A result is protected against the kill switch only once it is in both archive copies (§2d).

**The credential boundary between you and AI agents (A-048).** "Only your account can approve large jobs" is not a control if an agent running in your macOS session can use your Google Cloud credentials. So:
- **Agents never have access to human credentials.**
  - AI coding agents run under a **separate macOS user** (`strathe-agent`). Its home directory holds no human `gcloud` configuration and no application-default credentials (`~/.config/gcloud/…`), and it cannot read yours.
  - If a separate user is impractical (decision #23), the alternative is that you never run `gcloud auth login` or `gcloud auth application-default login` on the development Mac at all. Your own cloud work then happens only in the Cloud Console or Cloud Shell in a browser.
- **The agent identity:** the agent user's `gcloud` configuration holds a dedicated low-privilege identity. Its only permission is to impersonate `sa-ci-submit`. No service-account keys exist for any other account.
- **Browser sessions are credentials too.** Browser-automation tools available to agents (the in-app browser, Claude in Chrome) are never used on the Google Cloud console, and the browser profile agents use is not signed in to your Google account.
- **Approval is a separate path:**
  - Studies jobs are submitted **only** through a Cloud Build trigger in `strathe-studies` with **approval required**; the approved build calls the studies coordinator as `sa-studies-submit`.
  - Anyone with repository access, an agent included, can request a run by pushing a job definition and then a tag `study-<job_id>` (A-101). The trigger starts on such a tag only, and nobody invokes it by hand. The build it creates stays pending, and starts only if you approve it.
    - **Why not by invoking it:** Google uses one permission, `cloudbuild.builds.create`, for creating, editing, deleting and running a trigger (its page on Cloud Build roles and permissions, read 27 Dec 2026). Whoever may invoke the trigger may also edit it, and switch the approval off.
    - **So no agent's account, and no account that an agent can act as, ever holds `cloudbuild.builds.create` in `strathe-studies`.**
    - **The build's steps are stored in the trigger, not read from the pushed commit.** Otherwise an agent could write the steps that run as `sa-studies-submit` once you approve.
  - **Only your Google account**, holding the Cloud Build approver role and signed in with 2-step verification in the console, can approve it. The approved build runs the runner as `sa-studies-submit`.
  - **No person or agent impersonates `sa-studies-submit` directly,** your own account included. Only the approved build's identity can act as it.
  - The approval (who, when, build ID) is written into the reservation, the spend record and the job manifest.
  - **An approval counts for one job only, the one you saw (A-101).** The runner's own code still comes from the pushed commit, so the studies coordinator doesn't trust what the build tells it. It takes only the build's ID, and reads that build from Cloud Build itself. It refuses unless all of these hold:
    - `buildTriggerId` is the studies trigger's, and `status` is `WORKING`;
    - `approval.state` and `approval.result.decision` are `APPROVED`, and `approval.result.approverAccount` is your account;
    - the job definition is the one in the commit that Cloud Build names for that build, read by the coordinator from GitHub, and its job ID is the one in the tag. A copy sent by the caller is never used;
    - **the file is `jobs/<job_id>.yaml`, and the image is the one that the commit's `build.json` files with `t1_exit` 0 name (A-103).** The commit can't hold the digest of its own image. If they name none, or two different ones, the study is refused;
    - **your account's address is set when you deploy the coordinator, and is in no file in Git (A-103).** If it isn't set, every study is refused. Manifests name the approver, so the address is in the results bucket, and nothing that goes into Git may quote it, logs and tests included. Tests use a made-up address on `example.org`;
    - no reservation was ever made for that build ID. This is checked in the reservation's transaction, so one approval can't be used twice.
    - **Not documented by Google (fields as on its reference page for builds, read 27 Dec 2026):** which field holds the tag and the commit of a build that a GitHub tag started. The first studies build has to show it. Until then the coordinator refuses every studies job.
- **No path to the approval settings (A-056).** Cloud Build Editors can update triggers, including turning their approval requirement off; the Cloud Build Approver role approves builds. The agent identity holds **neither**, and has no permission on the coordinators, the watchdog, the budget documents, `jobs/prices.yaml` deployment or IAM.

**Identity and access (least privilege).**

| Principal | Can | Cannot |
|---|---|---|
| `sa-build` (Cloud Build, in `strathe-ci`; `strathe-studies` has none until something there builds an image, A-103) | Read the GitHub source; push to Artifact Registry; write `results/ci/` | Touch datasets; create Batch jobs |
| `{number}@cloudbuild.gserviceaccount.com` (Google's older Cloud Build account, in `strathe-ci`; A-098) | Create builds, through our role `stratheBuildStarter`, whose one permission is `cloudbuild.builds.create`. That permission also allows editing the triggers in `strathe-ci` (A-101), so no person or agent may act as this account. Google's triggers use this account to create every build; the build itself runs as `sa-build` | Read, change or delete stored objects; push images; hold `roles/cloudbuild.builds.builder`, which Google gives it |
| `sa-ci-submit` (impersonable by the agent identity and by you) | Invoke the CI coordinator; read T1 reports (`results/ci/`) and its own jobs' status through the coordinator; read the registry `strathe` (A-103) | **Read any dataset, sealed or not** (A-060); create or view Batch jobs directly; anything in `strathe-studies`; read study results; delete objects; change IAM |
| `sa-studies-submit` (used **only** by the approved Cloud Build trigger in `strathe-studies`) | Invoke the studies coordinator | Be impersonated by any person or agent; create Batch jobs directly; change IAM, buckets or quotas |
| `sa-coordinator-ci`, `sa-coordinator-studies` (inside the coordinator service only) | Create Batch jobs in their own project; act as `sa-runner-*`; write budget documents, reservations, spend records and actual costs (`ledger/actual/`); read `incidents/` and charge what it records; read `cancellations/` (A-102) and the watchdog's heartbeat (A-103); read the registry `strathe`, Batch's record of each task (`batch.tasks.get`, `batch.tasks.list`) and Batch's logs, all in their own project except the registry, which is in `strathe-ci` (A-103); read the billing export; in `strathe-studies` only, read the private input lists (`job-inputs/`) and look up a build (`cloudbuild.builds.get`, and no other permission on builds) (A-101); make access tokens for their own project's `sa-job-storage-*`, and for no other account (A-105). **Storage rights of their own, for these and nothing else (A-105):** create the record of a job that has no manifest (A-101) or was cancelled after its manifest was written (A-102), and the files of a job that A-103 names (its definition, its facts and its two exported logs, the job's and its finalization's); create the spend records and the actual costs under `ledger/`, and read the actual costs for the daily check (A-104); read and list a job's folder under `results/`, for its record, its facts and the cost of its archive copy; read the `build.json` files of a commit there (A-103); and in `strathe-studies` only, read the private lists in `strathe-data-partner/job-inputs/` (A-101) | Be impersonated by any person or agent; change IAM; read the sealed bucket or the sealed-set key; read a data tier, except the private lists in `job-inputs/`, or `checkpoints/` with rights of their own, or create anything under `results/ci/`, by a condition on the object's name (A-105) |
| `sa-job-storage-ci`, `sa-job-storage-studies` (one in each compute project; only the source of the jobs' tokens, A-105) | Read and list the data tiers that its project may use: `strathe-data-open`, and in `strathe-studies` also `strathe-data-partner` without its `job-inputs/`, the private lists, by a condition. In the results and checkpoint buckets that its project's jobs may use, read and create objects only under `results/`, without `results/ci/`, and under `checkpoints/`, by a condition on the object's name; and list these buckets (A-100: a token can't allow more than its account may do) | Anything else: it can't read a private list in `job-inputs/`, or read or create under `ledger/` or `results/ci/`, no right but storage, no program runs as it, nothing is overwritten or deleted, the sealed bucket isn't read. Only its own project's coordinator can make a token for it |
| `sa-runner-01` … `sa-runner-NN` (inside jobs; **each leased to one job at a time**, A-067) | Ask the coordinator for the tokens of **the job it is leased to**: read that job's declared inputs, create objects under that job's `results/` and `checkpoints/` prefixes, read and list both (A-100). **With rights of its own (A-103):** report its state to Batch (`batch.states.report`), write log entries (`logging.logEntries.create`), and read images from the registry `strathe` in `strathe-ci`, which the runners of `strathe-studies` may too | Hold **any** storage permission of its own; get, read or request another job's token; delete or overwrite any object; read the sealed-set key |
| `sa-unseal` (the unseal job only) | During the logged unseal window: read the sealed ciphertext and the sealed-set key | Anything outside the window; anything else |
| `sa-watchdog` | List, read and cancel Batch jobs; read reservations; settle them and release expired leases, which writes the reservation and the budget document; create records under `cancellations/` and `incidents/` in Firestore (A-101); keep the list of each job's VMs under `vms/` there (A-104); list compute resources and delete unattached, job-labelled disks (A-068); write its heartbeat, as a metric and to Firestore (A-103) | Create jobs; write results; change the allowance, which is in the coordinator's configuration |
| `sa-coordinator-timer` (Cloud Scheduler, one in each compute project; A-103) | Call one address of the coordinator in its own project, without input | Anything else |
| `sa-watchdog-timer` (Cloud Scheduler, one in each compute project; A-107) | Start the job `strathe-watchdog` in its own project, with the settings that the job has | Anything else |
| Cloud Run's service agent of `strathe-studies` (Google's own, `service-<project number>@serverless-robot-prod.iam.gserviceaccount.com`; A-107) | In `strathe-ci`: read images in the repository `strathe`, by a grant on that one repository. In its own project: what Google gives it | Anything else in `strathe-ci` |
| `sa-archive-open` (impersonable only by you, from your own macOS account; A-069, A-071) | Read open-tier data, `strathe-results`, logs, images, build records and the billing export; create receipts under `ledger/archive/` in `strathe-results` (A-099) | Read partner data, restricted results or sealed ciphertext; delete or overwrite anything; read any secret; create jobs; be impersonated by an agent |
| `sa-archive-restricted` (impersonable only by you, from your own macOS account; A-071) | Read `strathe-results-restricted`, `strathe-sealed` (**ciphertext only**), and those prefixes of `strathe-data-partner` whose data-rights record allows archive copies; create receipts | **Read the sealed-set key, or decrypt anything**; read a partner prefix without that permission; delete, overwrite or change any source object; create jobs; be impersonated by an agent |
| `sa-deletion` (**disabled by default**; you enable it for one logged request at a time; A-072) | List and delete the objects named in an approved deletion request; create its tombstone | Read object contents; touch objects outside the request; be used by any routine job; be impersonated by an agent |
| Your Google account | Approve studies builds; administer the projects | Be stored where agents run |
| The agent identity (`strathe-agent` user) | Impersonate `sa-ci-submit` | Read any dataset, sealed data, job input tokens or study results; read human credentials; approve builds or edit triggers (no Cloud Build Editor or Approver role); act as `sa-studies-submit`; write budget documents; deploy the coordinator or watchdog; use the console |
| AI coding agents | Write code locally; push branches; submit small `strathe-ci` jobs through the CI coordinator; request (not approve) studies runs | Hold Owner or Editor roles; approve their own large jobs; merge without the gate |

**Data access through jobs (A-060).** v8 let `sa-ci-submit` read datasets. The agent impersonates that account, so it would have had a direct path to every dataset. Now nobody who submits jobs can read data:
- **Data tiers, by bucket:** `strathe-data-open` (your own and public data), `strathe-data-partner` (partner recordings, only after rights and P-0.12) and `strathe-sealed` (ciphertext).
- **Inputs are staged, not mounted.** The task asks the coordinator for a **downscoped token**, copies its declared inputs, checks their SHA-256, and computes.
  - The token covers exactly four things: reading the job's declared inputs, with a listing of its declared input folders; creating objects under the job's own `results/<job_id>/` (in the results bucket the coordinator chose, A-071) and `checkpoints/<job_id>/`; reading and listing its own `checkpoints/<job_id>/`; and reading and listing its own `results/<job_id>/` (A-100).
    - **Why its own results:** a retry after the commit, a second attempt at once and the finalization must read `COMPLETE.json` and the committed files. Without that, no job could be finalized.
    - **What it still can't do:** read, list or create anything of another job, or overwrite or delete anything.
    - **It needs no further access rule:** one rule may hold both the reading and the creating role for a prefix, and Google's condition `objectListPrefix` limits a listing to a prefix (Google's page on Credential Access Boundaries, read 27 Dec 2026). P-0.12 tests it on real tokens.
  - It lives for at most 15 minutes and is renewed while the job runs. A retry asks again, for the **same** declared inputs.
- **One job can't reach another's data (A-067).** v8.1 said a token was "readable only by that job's runner", but every job in a project ran as the same runner account. So job A's runner could have read job B's secret. Now the boundary is a real identity:
  - **A runner account is leased to one job.** Each project has a small pool of runner accounts. The reservation transaction leases one to the job, and no other job can hold it at the same time.
  - **A lease is returned only when it is safe:** all VMs and disks of the job and of its finalization are confirmed gone (A-101), and the longest-lived token has expired. The pool has twice as many accounts as `max_concurrent_jobs`, so this wait doesn't hold up new jobs.
  - **Tokens are handed over directly, never stored.** The runner calls the coordinator with its Google-signed identity token. The coordinator checks the account, the VM and the live lease, and answers only for that job. v8.1's per-job Secret Manager secret is gone, so there is no stored token to steal.
  - **How a token is made (A-105).** The coordinator asks Google for a token of its project's `sa-job-storage-*` that lives for less than 15 minutes (`generateAccessToken`), and exchanges it for one with the job's access boundary. Only the second leaves the coordinator.
    - **Why not from its own account:** a token of Cloud Run may live for an hour, and Google refuses to make an account a new token from a short-lived one of the same account (Google's page on service account credentials, "Self-impersonation", read 29 Dec 2026).
    - **The right to do so** is a role of our own with the one permission `iam.serviceAccounts.getAccessToken`, granted on that one account and not on the project. Google's role for it, `roles/iam.serviceAccountTokenCreator`, may also sign data in the account's name (Google's pages on IAM's roles and on custom roles, read 29 Dec 2026). The service `iamcredentials.googleapis.com` has to be on in both compute projects.
    - **Its folders are a condition on the right (A-105),** not only our code: under `ledger/` it could take the place of a job's actual cost, and under `results/ci/` that of a build's record, because each file is created once; and the lists in `job-inputs/` hold the partners' addresses and hashes, which no job may have as an input. Listing is the exception: Google can't limit it to a folder for an account, only in a token's access boundary. So the account could list the names in the whole bucket, and a job's token only those of its own folders (Google's pages on Cloud Storage's conditions and on the attributes of conditions, read 30 Dec 2026).
    - **What it gives:** the coordinator's own token, which it holds all the time, no longer opens a data tier, except the private lists in `job-inputs/`, or a checkpoint. **What it doesn't give:** a wall inside the coordinator. Its code could still ask for a token of that account without a boundary, for up to an hour. So the boundary and the 15 minutes are rules of our code, with tests. What the CI coordinator can't pass in any case is its account's rights: the open tier.
    - **Not on Google's page:** that the exchanged token ends no later than the first one, if that is a service account's. P-0.12 tests it.
  - **Output is isolated too.** v8.1 checked only reads. Any runner could have created files under another job's `results/` prefix. Now runner accounts hold no storage permission at all, and the token allows creation only under the job's own prefixes.
  - **What a runner account may do by itself (A-103).** Google's pages name the first for every account of a job but its default one, as `roles/batch.agentReporter`, whose one permission it is, and the second for a job that writes logs (the pages on starting with Batch and on Batch's roles, read 27 Dec 2026). The third lets the VM fetch the job's image, which holds code and no data. None of them reads or writes a bucket.
  - **What this can't promise.** These tokens are bearer tokens: whoever holds one can use it until it expires, and Google does not tie it to a runner. So the plan doesn't claim that a leaked token would be refused. It makes a token unobtainable by other jobs, keeps it out of logs, manifests and job definitions (checked by a scan), and limits it to one job's files for 15 minutes.
- **A job on partner data names them in Git by registry code only (A-101).** The repository is public, and A-082 keeps partner file names, counts and hashes out of it.
  - **In Git,** the job definition has one entry for each partner dataset, with its registry code (for example `partner_a_flights`) and nothing else: no address, hash, size or number of files.
  - **The private list** is `strathe-data-partner/job-inputs/<job_id>.json`, in `strathe-studies`. Your side writes it, once per job and create-only. For each code it gives the addresses and SHA-256 values.
  - **The studies coordinator merges the two,** then makes every check on the merged definition. It refuses the job if there is no list, or if the list and the definition don't name exactly the same codes. The CI coordinator refuses every definition that names a partner code.
  - **The merged definition and the manifest stay in `strathe-results-restricted`,** under `results/<job_id>/`. The merged definition's SHA-256 stays out of Git too: a definition has no random part, so someone could guess its content and confirm the guess.
- **What an agent can reach, stated exactly:** through jobs it submits in `strathe-ci`, at most the open tier, because the CI coordinator can mint tokens only for that tier: `sa-job-storage-ci` may read no other (A-105). Partner and sealed data are reachable only by approved studies jobs. Any dataset a job reads counts as a use in the data-use ledger, whoever submitted the job.
- **Study results** may contain partner-derived data. The agent can't read them; it sees T1 reports only.

**Storage and integrity.**
- **Buckets:**
  - `strathe-data-open` and `strathe-data-partner`: inputs, by data tier (A-060), readable only through per-job tokens;
  - `strathe-results`: write-once results and manifests of jobs whose inputs are all open;
  - `strathe-results-restricted` (A-071): the same, for any job that read partner or sealed data. The coordinator picks the bucket from the **most restrictive input**, never from the job's own claim, so partner-derived output can't land in the open bucket by mistake;
  - `strathe-checkpoints`: lifecycle deletion after 30 days. **Object versioning and soft delete are off here (A-068):** otherwise a deleted checkpoint would live on as a hidden version, and be billed. Checkpoints are create-only, so nothing needs versioning;
  - `strathe-checkpoints-ci` (A-103): the same settings and the same deletion after 30 days, for the jobs of `strathe-ci`. They can't use the other one, which is in `strathe-studies` and may hold what was made from partner data;
  - `strathe-sealed`: ciphertext only.
- **Which project holds which bucket (A-091):** the open tier's buckets, `strathe-data-open` and `strathe-results`, and `strathe-checkpoints-ci` (A-103) are in `strathe-ci`, because `sa-ci-submit` reads `results/ci/` and may reach nothing in `strathe-studies`. The restricted ones, `strathe-data-partner`, `strathe-results-restricted` and `strathe-sealed`, and `strathe-checkpoints`, are in `strathe-studies`. `strathe-store` has no working bucket; only the archive accounts write there (§2d).
- **Bucket settings:** uniform bucket-level access and public-access prevention enforced on every bucket. Object versioning on (except for checkpoints), and a retention policy on `strathe-results`, so authoritative results can't be deleted or replaced during the retention period.
- **Retention never blocks a deletion we owe someone (A-072).**

  | Bucket | Retention policy | Bucket Lock (irreversible) |
  |---|---|---|
  | `strathe-results` (open inputs only) | Yes, for the results retention period | Allowed, but only after P-0.15 passes, and only as a dated amendment |
  | `strathe-results-restricted`, `strathe-data-partner`, `strathe-sealed` | **None.** Overwriting and deleting are prevented by IAM: no routine account holds delete permission | **Never** |
  | `strathe-data-open` | None; open data can be fetched again | Not needed |

  - A retention policy that isn't locked can still be shortened or removed by a project administrator. A locked one can't, by anyone, until every object has aged past it. That is why no bucket that may hold partner data is ever locked.
  - In the three restricted buckets, soft delete and object versioning are **off**. Otherwise a deleted partner file would survive as a hidden copy. Write-once creation and the two archive copies protect against accidents instead.
- **Checksums:** Cloud Storage records MD5/CRC32C, which detect corruption but don't identify content. Every input and output therefore also carries a **SHA-256**, verified **inside the container** before an input is used (P-0.6).
- **Ledger entries** cite `gs://strathe-results/results/<job_id>/manifest.json` (A-099) with its SHA-256.
  - **For a job on partner data (A-101),** the entry gives the job ID and the SHA-256 of the whole manifest, and nothing else computed from partner data. It does so only if that partner has agreed to publish the claim (A-085). It doesn't name the bucket. Whoever holds the private manifest can show that it is the one the claim rests on. The hash can't be used to confirm a guess, because every manifest holds random attempt IDs of 122 random bits each.

**Data governance in the cloud.**
- **Upload rule:** a dataset is uploaded only if its data-rights record permits cloud storage and processing in the declared region. **For internal testing, the partner flight logs and pool recordings are permitted by your decision of 22 Dec 2026 (A-085),** once P-0.12's access tests pass, and they are encrypted as A-084 says.
- **No partner upload before the access tests pass (A-060):** P-0.12 must pass on the real projects first. Until then, `strathe-data-partner` stays empty. **The one exception is the first archive copy (A-095):** it goes to `strathe-store`, not `strathe-data-partner`; it is encrypted on the Mac with each partner's own key, which never reaches the cloud; and no agent, job or runner has any role in `strathe-store`, so the access paths P-0.12 tests don't reach it. The rule stands for every other upload.
- **Upload job:** uploads are themselves jobs: SHA-256 before and after, recorded in the data-use ledger.
- **Sealed set:**
  - Uploaded **encrypted**.
  - The custodian adds the key to Secret Manager **only for the unseal window**, with access logged, and disables the key version afterwards.
  - The unseal job is the only principal granted access.
- **Human inspection:** viewing data in the console or downloading it counts as human inspection in the data-use ledger. **The one exception is the archive tool (§2d):** it copies and hashes files without showing them, and is logged as `archived`. Opening an archived file counts as inspection, exactly as it would in the cloud.

| ID | Claim | Kind |
|---|---|---|
| P-0.3 | The runner refuses: a dirty tree, an unpushed SHA, a SHA without a green `strathe-t1`, an image whose revision label differs from the SHA, and an image that no `build.json` of the SHA names with `t1_exit` 0 (A-103). In `strathe-studies` the coordinator refuses these, and the runner only sends the build's ID | Tested property (negative tests), T1 |
| P-0.4 | The coordinator refuses: E above `max_estimated_cost_usd`; W above `max_cost_usd_hard`; a `max_cost_usd_hard` that N_vm machines could reach before the deadline (A-102); a `max_wall_clock` below the planned duration with the finalization's own time, on hand-worked cases (A-106); a job that would take committed spending (plus the contingency) over the allowance; a job beyond `max_concurrent_jobs`; a job over the approval threshold submitted to `strathe-ci`; and a T2/T3 job when the price table is over 30 days old, lacks an entry the job needs, or is for another region (A-076). **The studies coordinator also refuses (A-101):** a build of another trigger; one that isn't approved, or was approved by another account; one that isn't running; a definition that isn't the one in the build's commit, or whose job ID isn't the tag's; and a second use of a build ID. W includes every resource term and the measured L_watch, on hand-worked cases (Appendix A) | Tested property, T1 |
| P-0.5 | IAM (data access is tested separately in P-0.12): `sa-runner-*` cannot delete or overwrite in `strathe-results`; `sa-ci-submit` and `sa-studies-submit` cannot create Batch jobs directly; `sa-ci-submit` cannot reach `strathe-studies`; nobody can impersonate `sa-studies-submit` or the coordinator accounts; **the tokens' source (A-105):** each coordinator can make an access token for its own project's `sa-job-storage-*` and for no other account, and can't sign in its name; the agent identity, both submitters, a runner, the watchdog, the timer's account and the other project's coordinator can't make one; `sa-job-storage-*` can't create an object under `ledger/` or `results/ci/`, or read one there or in `job-inputs/`, and a coordinator can't create one under `results/ci/`; `sa-watchdog` cannot create jobs; **the watchdog's timer (A-107):** `sa-watchdog-timer` can start `strathe-watchdog` in its own project, and can't start it with other settings, start any other job or the other project's watchdog, call the coordinator, create a Batch job, or read Firestore, a bucket or an image; the agent identity and both submitters can't act as it; **the images for `strathe-studies` (A-107):** a deployment there takes its image from the repository `strathe` in `strathe-ci`, and the access lists of `strathe-ci` give Cloud Run's service agent of `strathe-studies` the reader's role on that repository and nothing else (each checked by attempting it in a dry-run project, except this last half, which is read from the access lists, because nobody can act as Google's agent) | Tested property, T1 |
| P-0.6 | A job aborts before computing if any input's SHA-256 differs from the job definition | Tested property, T1 |
| P-0.7 | Write-once with recoverable retries (A-049): (a) a second write to an existing object fails; (b) a task killed after writing three of its files but before `COMPLETE.json` is retried into a new attempt prefix, commits, and its outputs are bitwise identical to an uninterrupted run; (c) a retry after the commit exits without recomputing; (d) of two concurrent attempts exactly one commits, and the other verifies matching checksums; (e) resume picks the highest valid checkpoint and skips a corrupted one | Tested property, T1 |
| P-0.8 | Reproducible image (A-047): two uncached Cloud Build runs of the same SHA, on different days, give the same digest; the image contains no build-time values | Tested property, T1 (Phase 0), T2 on changes |
| P-0.9 | Credential boundary (A-048, A-056): from the agent user, each of these fails: reading the human credential paths; impersonating `sa-studies-submit`; approving a pending build; **editing or invoking the studies trigger, or turning off its approval requirement; creating any build in `strathe-studies`** (A-101); writing a budget document; deploying the coordinator or watchdog; creating a Batch job directly | Tested property (negative tests), T1 |
| P-0.10 | Watchdog (A-048, A-055): in `strathe-ci`, a test job is cancelled at its deadline; another is cancelled when accrued cost passes a tiny ceiling, which the watchdog's own setting gives it (A-102); an expired reservation is released; the heartbeat alert fires when the watchdog is paused. **L_watch is measured** over ≥ 20 cancellations, from the threshold crossing to the last VM and disk deleted, and the value W uses is 1.5 × the largest | Tested property (with a measured bound), T1 |
| P-0.11 | Atomic reservations and recovery (A-055, A-061): (a) 20 concurrent submissions whose combined W exceeds the remaining allowance never commit more than it, never exceed the slot limit, and refused or failed ones leave the budget documents unchanged; (b) **fault injection:** the job is created, but the coordinator is killed before it receives or saves the response. After the lease, recovery finds the job by name, records its UID and keeps the reservation; no other submission can spend it; (c) the job is never created: the reservation is released only after the second confirmed absence; (d) the Batch lookup fails: nothing is released; (e) a repeated create for one reservation never yields a second job; (f) a job appearing for a released reservation is cancelled; (g) reconciliation replaces W with the actual cost; (h) a charge that arrives after it is in the next remainder, and is counted once (A-104); (i) a job is refused if the allowance doesn't also hold what an open incident will cost until its deadline plus L_watch (A-104) | Tested property, T1 |
| P-0.12 | **Data access (A-060), attempted through the agent identity and `sa-ci-submit`.** Each fails: reading an open-tier object, a partner object or a sealed object; reading a job's input token; viewing a job's specification; reading a study result; reading the sealed-set key. From a runner, each fails: reading an object its job didn't declare; reading any dataset without a token; reading a sealed object. **Between jobs (A-067),** with jobs A and B running at once under different leased accounts, each fails: runner A asking the coordinator for B's token; runner A impersonating B's account; A's token reading or listing B's inputs, results or checkpoints, or creating an object under B's prefixes; any runner storage call without a token. A deliberately copied token of B works only on B's declared files and fails once it expires, within 15 minutes (this documents the bearer-token limit). After job B ends, its account gets no new token, and the account isn't leased again until B's VMs are gone and its last token has expired. A scan finds no token in logs, manifests, job definitions or results. From the CI coordinator, minting a partner-tier token fails. **The tokens' source (A-105):** the coordinator can make a token for its own project's `sa-job-storage-*`, and the job's narrowed one reads the job's declared input; the agent identity, both submitters, a runner, the watchdog and the other project's coordinator can't make a token for `sa-job-storage-*`; a coordinator can't read a data tier or a checkpoint with its own token, except that the studies coordinator reads a private list in `job-inputs/`; and an exchanged token fails no later than the one that it was made from. The sealed-set key is readable only by `sa-unseal`, and only during the window | Tested property (negative tests), T1; **required before any partner upload** |
| P-0.13 | Cost bound (A-062): (a) over test jobs including forced preemptions, the VMs Batch actually runs at once never exceed N_vm; (b) with the watchdog paused, every task stops within a minute of the deadline through its own guard; (c) while the heartbeat is missing, older than 15 minutes or from the future (A-103), the coordinator refuses reservations; (d) a specification using a prohibited resource, an existing disk, or raw Batch JSON, is refused; **resource clean-up (A-068):** every disk of every test VM has `autoDelete` on and is gone within L_watch, including after a cancellation, a preemption and a failed task; a planted orphan disk is found and deleted by the sweep, and a planted snapshot raises the alert; with the sweep's delete permission removed, the alert still fires, so a failed clean-up can't be silent; a task that exceeds its object or request limit stops; a deleted checkpoint leaves no billable version; (e) after a week of test jobs, attributed job costs plus the overhead line match the project's billing export within 10% | Tested property, T1 (e: T2) |
| P-0.14 | **The archive (A-069).** (a) After export, every file of every finalised job, **open and restricted**, is on the drive with the SHA-256 in its manifest, or in the archive's receipt for the files that a manifest can't hold (the finalization's log, A-103), read back from the disk itself, and so is every file of every job that ended with `NO_MANIFEST.json` (A-103 n), and **every item in §2d's export table was exported by an account that is allowed to read it** (A-071); (a2) `sa-archive-restricted` reads a permitted partner prefix and the sealed ciphertext, but fails to read the sealed-set key, a partner prefix without archive permission, or to delete or overwrite anything; `sa-archive-open` fails to read any restricted object; (a3) every read by either account appears in the data-use ledger as `archived`, matching Cloud Storage's own access log; (b) unplugging the drive in the middle of a copy leaves no file that looks complete, and the export resumes; (c) a file corrupted on purpose is found by the monthly check and restored from the second copy; (d) a wrong, full or unencrypted drive is refused, by volume ID rather than by name; (e) from the agent account, reading the restricted volume, and changing or deleting anything on either volume, fails; (f) a scan finds no key, token or credential on the drive; (g) cloud clean-up refuses any object that lacks two verified copies; (h) **restore test:** on a clean folder with no access to Google Cloud, a CLEAN_REFERENCE result is restored from the drive, its hashes verify, and its archived image loads and passes T1 | Tested property, T1 (h: T2, repeated every quarter) |
| P-0.15 | **Deletion on request (A-072),** rehearsed with a synthetic "partner" dataset that has been uploaded, used in a job, checkpointed, fitted, archived to the drive and the cloud copy and cited in a claim: (a) the tool finds every copy and every derived object from the manifests alone, and a planted extra copy that is in no manifest is found by the hash scan, and so are the private input list and merged definition of a job that ran and the list of a job that was refused, by their codes, and the outputs of a job that was cancelled before it had a manifest (A-101); (b) after deletion, no listing in any bucket, including hidden versions and soft-deleted objects, shows the data, neither the drive nor the cloud copy holds it, its key is gone, and its entries are gone from `MANIFEST.sha256` and every copy of it, with every other entry unchanged (A-096); (c) the monthly archive check and the next export **don't bring it back**, and they and a restore stop if the private record that the Git file names is missing or unreadable (A-096); (d) the tombstone holds no data values, and the file in Git holds no hash, object, job or place (A-096); (e) every claim that depended on it is marked `EVIDENCE_WITHDRAWN`, and the affected bundle's statuses change as §2d says; (f) with the drive unplugged, the request stays `DELETION_PENDING` and can't be closed; (g) a request touching an object under a retention policy is refused **at upload time**, i.e. partner data can't enter a bucket with retention | Tested property, T1; **required before any Bucket Lock, and before any partner data leave the project (A-085)** |
| P-0.16 | **Rights travel with the data (A-079).** In a synthetic chain (dataset → fit → bundle → fleet truth → trained policy → claim) with one `UNRESOLVED` input among cleared ones: every descendant is `UNRESOLVED`; building a customer bundle or a README entry from any of them is refused, naming the dataset; internal jobs still run; changing the record to `CLEARED` clears them with no other edit; a file with no recorded inputs counts as `UNRESOLVED`, never as cleared | Tested property, T1 |

### 2d. The archive: everything on your external drive (A-069)

**The goal:** no result, recording or log is ever lost, whether the cause is a Google Cloud trial ending, a deleted bucket, a failed disk or a mistake.

**Why it can't wait.** When the Free Trial ends, Google stops its resources, and after a 30-day grace period permanently deletes them unless you upgrade. Without an export, every authoritative result would go with them.

**One drive is a copy, not a guarantee.** Drives fail, get dropped, lost or stolen, and a mistaken delete reaches a plugged-in drive too. So the rule is:

> **Data is safe only when two verified copies exist on separate devices, one of them kept somewhere else.** Until then the archive shows it as `ONE_COPY`, never as `SAFE`.

- **The two copies are the drive and the `strathe-store` archive (A-091).** A working bucket never counts as one of them: jobs can write to it, and the kill switch can cut it off at any moment. A result that is only in a working bucket is `ONE_COPY` at best.

- **Copy 1:** the archive drive, plugged into the Mac.
- **Copy 2 (A-084): an encrypted copy in Google Cloud Storage,** because this drive is the only one you have. Everything below that says "the second drive" or "both drives" means the drive and this cloud copy.
- **Illustration:** if a drive has a 2% chance of failing in a year, one drive has about a 6% chance of failing within three years. The cloud copy covers that, and also covers the drive being dropped, lost or stolen, because it is somewhere else.

**How the cloud copy is set up, so it is a real second copy and not just more cloud (A-084):**

| Risk | Protection |
|---|---|
| The credit runs out or expires (90 days), and the kill switch stops billing (A-090) | **No upgrade to paid spending: you decided on 25 Dec 2026 to use only the Free Trial credit.** When the kill switch unlinks billing, the cloud copy stops being served and Google may delete it after a grace period. So the cloud copy is **temporary**: before the credit's end (at the latest when gross use passes $200, or 75 days after the trial started), everything is verified on the drive and the archive returns to `ONE_COPY` for anything without another copy. A second physical drive, or a paid archive at about $1 a month, are the only ways back to two copies; both need your decision |
| A mistake, an agent or a runaway job deletes it | It lives in **its own project, `strathe-store`**, with no compute, so no job ever runs there. Only `sa-archive-open` and `sa-archive-restricted` can write to it, and they can create objects but not delete or overwrite them. **The one exception is the first copy (A-094):** it is made before those accounts exist, with your own login, using only `scripts/archive/archive_copy.py`, and the login is revoked afterwards. No agent identity has any role there |
| Accidental deletion by you | Soft delete is on for open data, for 30 days |
| Google reading partner data | **Restricted data are encrypted on the Mac before upload,** with a key per partner kept in your password manager, never in the cloud. Google stores only ciphertext |
| Losing your password manager (A-088) | It holds every key: the drive's volumes and each partner's cloud key. Losing it would make **both** copies unreadable. Its emergency or recovery kit is printed and kept off-site, for example with family |
| A deletion request (§2d) | Destroying that partner's key makes their cloud copy unreadable at once; the ciphertext is then deleted as well. That is why restricted data have no soft delete and no retention lock |
| A cloud outage, or losing the account | The drive is copy 1. **Both copies would have to fail together** |

- **Storage class:** Archive storage, the cheapest class, for data read only in a restore. At an illustrative $0.0012 per GB-month, today's data (tens of GB) cost a few cents a month. A full restore costs a few dollars in retrieval and download. Prices are refreshed as A-076 says.
- **Archive storage charges for at least 365 days** for each object, even if it is deleted sooner. That makes early deletion cost a little, but doesn't prevent it.
- **Region:** a different region from the computing project's, so one regional outage can't take both the working data and the copy.
- **The Mac keeps a small third copy** of what can't be recomputed and is small: the ledger, manifests, registry and a repository bundle (under 1 GB). The Mac has only about 27 GB free, so it can't hold more.
- **This drive is probably a hard disk** with no readable health data. The monthly check (below) is therefore what warns of failure. Any read error starts a full copy from the cloud onto a replacement drive.
- **If you later get a second drive,** it becomes copy 2 and the cloud copy becomes a third. Nothing else changes.

**What the drive looks like today** (checked read-only on 20 Dec 2026). The attached volume `Expansion` is a 2 TB external USB drive with about 1.95 TB free. Four things need fixing in Phase 0:

| Found | Why it matters | Fix |
|---|---|---|
| By its README, project data was **moved** here from the Mac, and no Time Machine backup is set up | For much of the data, this may be the only copy | Make the second copy **first**, before anything else in this section |
| It is **not encrypted** | Whoever holds the drive can read private partner recordings | Encrypted volumes (below) |
| macOS **ignores file ownership** on it | Any account on the Mac can read and change every file, including the planned agent account. That would bypass every data-access control in §2c | Turn ownership on, and separate the restricted data |
| It reports itself as **not solid-state**, and its health (SMART) data can't be read | It is probably a hard disk rather than an SSD, and it can't warn before failing | Either type works here. The monthly check below replaces the missing health data |

**Two volumes, by who may read them.** Both are encrypted APFS volumes on the same drive, with ownership enforced and passphrases kept in your password manager:
- **Open:** your own and public data, the repository, images, T1 reports, the ledger.
- **Restricted:** partner recordings, study results that may contain partner data, and the sealed set's ciphertext. **Each partner gets a separate encrypted volume** inside this tier, so one partner's data can be destroyed without touching another's (A-072). It belongs to your macOS account, and is mounted only while you export, check or use it. The agent account can't read it.
- An agent working under **your** account can read whatever is mounted. So the separate agent account (decision #23) is now also what protects the archive.
- Converting the existing drive needs care: the second copy is made and verified first, and nothing on the original is erased before that.

**What is exported:**

| Folder | Contents | When |
|---|---|---|
| `01_raw_logs/`, `02_converted/`, `03_runs/` | The existing layout and its `MANIFEST.sha256`, unchanged | Already there; new recordings on arrival, **before** any processing |
| `01_raw_logs/external/<source_id>/` | External datasets exactly as downloaded, with their licence text, source page and download record (§2e) | On download, before anything opens them |
| `04_cloud/results/<job_id>/` | Every output, manifest, log export, attempt record and approval record | As soon as a job is finalised, or has ended with `NO_MANIFEST.json` (A-103 n) |
| `04_cloud/ci/`, `04_cloud/ledger/`, `04_cloud/billing/` | T1 reports and build records; reservations, spend records and receipts; the billing export | Weekly |
| `05_repo/` | A full git bundle (all branches and tags), the proof ledger and this plan | Weekly, and at each tag |
| `06_images/` | Each container image cited in the ledger, saved by digest, with the locked packages it was built from | When it is first cited |
| `07_sealed/` | The sealed set, **ciphertext only** | When it is sealed |

- **Never exported:** keys, passwords, tokens or credentials of any kind. The sealed-set key stays with the custodian, never beside its ciphertext.
- **A job that ended without a result (A-103 n),** one that has `NO_MANIFEST.json` and no `manifest.json`, is exported too, as it is, as soon as its `NO_MANIFEST.json` is written, under the state `ENDED_WITHOUT_RESULT`. It is never citable. Without it, the record of what the money was spent on would end with the credit. A job that has both files is exported as a finalised one, with its record, and stays not citable.
  - **What proves its files:** the SHA-256 of what the export read, after its MD5 was found equal to the bucket's, written into the drive's `MANIFEST.sha256` and into the receipt. Nothing claims that the set is complete beyond what `NO_MANIFEST.json` lists as committed.
  - **Whose data it is:** the bucket that it is in decides the tier, as for a finalised job; for a restricted one, the partner registry codes on its merged definition (A-101) name the partner, because a job that reads our own earlier results has no data-rights record for them.
- **Checkpoints** aren't exported by default, because a finished job doesn't need them and they can be recomputed. An unfinished job's checkpoints are exported before they expire if you want to keep them.

**Which account reads what (A-071).** v8.2 promised to archive partner recordings, restricted results and sealed ciphertext, but gave the archive account permission for none of them. Now each row of the table has an account that can read it, and none can read a key:

| Contents | Read by | Written to |
|---|---|---|
| Open data, open results, T1 reports, logs, images, ledger, billing | `sa-archive-open` | Open volume |
| Restricted results; partner data, where the data-rights record allows archive copies | `sa-archive-restricted` | Restricted volume |
| Sealed ciphertext | `sa-archive-restricted`, which has no access to the key and so can't decrypt it | Restricted volume |
| Repository bundle | Your own Git credentials | Open volume |

- **Two accounts, not one,** so the routine weekly export never holds permission to read partner data.
- **Partner recordings usually start on the drive** and are uploaded from it. For those, the export only confirms that the cloud copy's SHA-256 matches the archived original.
- **Permission is per dataset.** A partner prefix becomes readable to `sa-archive-restricted` only when its data-rights record says `archive_copies: allowed`, with the number of copies. No record means no access. **The one exception is the first copy (A-095):** both partners' data go into it, encrypted with that partner's own key, before their records exist. When T0-04 writes each record, it says `archive_copies: allowed` only if that partner's written agreement covers archive copies, and cites the agreement's date and SHA-256; it then counts this copy. If the agreement doesn't cover them, or the partner later refuses, its key is destroyed (§2d), which makes its cloud copy unreadable.
- **Every archive read is recorded** in the data-use ledger as `archived`, and compared with Cloud Storage's own data-access log each month. A read in one but not the other is an incident. Archiving doesn't count as using the data, because no value is shown to anyone.

**How an export works** (`scripts/archive_pull.py`, run from your account):
1. **Check the drive** by its volume ID, that it is encrypted, that ownership is on, and that there is room for the job plus 10%. Otherwise stop.
2. **Copy** into `incoming/`, never straight into place.
3. **Flush to the disk itself, then read the files back** and compare every SHA-256 with the job's manifest. A copy that was only checked in memory isn't checked.
4. **Move into place** in one step, mark the files read-only, and add them to `MANIFEST.sha256`.
5. **Write a receipt** to the cloud (job, volume ID, hashes, time), create-only.
6. **Upload to the cloud copy (A-084):** restricted data encrypted first, then read back and compared by SHA-256.

- It runs whenever the drive is attached. If the drive is unplugged, nothing is lost: jobs keep running, results wait in Cloud Storage as `ARCHIVE_PENDING`, and a reminder appears after 7 days.
- The drive is a **pull** target. No cloud service or job can write to it, so a cloud mistake can't reach it. Deletions are never copied to it either.

**When cloud data may be deleted.** Only when all three hold: two verified copies exist, the retention period is over, and you run the clean-up yourself. The ledger then cites the same SHA-256, with the archive as the location.

**Keeping it healthy:**
- **Monthly:** re-read every file and compare it with `MANIFEST.sha256`. A mismatch is repaired from the other copy and recorded, unless a tombstone says the file was deleted on request (A-072). The tombstones are on the restricted volume (A-096), so the check stops if one that Git names can't be read.
- **Every quarter:** the restore test, P-0.14(h). A backup that has never been restored isn't known to work.
- **The cloud copy (A-084):** every month, compare its object list and hashes with the drive's manifest. Every three months, restore a sample of files, including a restricted one, and check them.
- **Before unplugging:** eject the drive. Local scripts that use the old `~/strathe_*` links need it attached.

**Deleting a partner's data on request (A-072).** A partner's permission must cover the copies. If the partner asks for deletion, everything below happens, and it is the one deliberate exception to "never deleted".

**1. What is deleted.** The agreement with each partner states the treatment of class C **before** any data are used. Without that statement, the data aren't used.

| Class | Examples | On request |
|---|---|---|
| **A. The data themselves** | Raw recordings, converted files, staged copies, sealed ciphertext, private input lists and merged job definitions (A-101) | Always deleted |
| **B. Outputs that contain or closely follow the data** | Residual series, predictions at the recording's timestamps, plots, checkpoints, logs with values | Always deleted |
| **C. What was learned from them** | Fitted parameters, uncertainty, summary metrics, the vehicle bundle | As the agreement says: `keep`, or `delete` |
| **D. The record that it happened** | IDs, file hashes, dates, which claims were affected | Kept, as a tombstone with no data values: in full in a private record, and without hashes in Git (A-096) |

**2. How everything is found.** Every manifest lists its inputs by SHA-256, so derived objects are found by following those links from the dataset forward. A hash scan of every bucket, the drive, the cloud copy and the Mac then looks for copies no manifest mentions.
- **Private input lists and merged definitions (A-101)** hold a partner's addresses and hashes, and neither search above finds them: no manifest names them, and they aren't copies of a file. So each carries its partner registry codes as object metadata, which a listing shows without opening the file. On a request, every list in `job-inputs/` and every merged definition with one of that partner's codes is deleted (class A), also when the job was refused or never ended, and when the file names another partner's data too.
- **A job without a manifest (A-101)** has outputs that no manifest leads to. Its merged definition's codes lead to its job ID, and so to everything under its `results/<job_id>/` and `checkpoints/<job_id>/`.
- **The lists aren't archived,** because the merged definition holds the same and is exported with the job's results. Its archived copies are deleted with the partner's volume and key, as in step 5 below.

**3. The order of deletion.**
1. **Record the request:** who asked, when, the scope and the deadline from the agreement (30 days if it names none). You approve it in the console, and `sa-deletion` is enabled for this request only.
2. **Stop use:** the dataset is marked `WITHDRAWN` in the registry. The coordinator refuses any job that names it, and running jobs that use it are cancelled.
3. **Write the tombstone first,** so nothing restores the data while the deletion is under way: the private record, then the file in Git (A-096).
4. **Cloud:** delete the objects in every bucket, then list hidden versions and soft-deleted objects to confirm none remain. Google removes data from its own internal systems on its own schedule, and the confirmation to the partner says so.
5. **Archive drive, then the cloud copy.** On the drive, each partner's data sit in **their own encrypted volume**. Deleting that volume destroys its key, which removes everything in it at once, snapshots included. Deleting single files isn't enough: solid-state drives and APFS snapshots can keep old blocks. In the cloud copy, destroy the partner's key, then delete the ciphertext (A-084). In both, take the partner's entries out of `MANIFEST.sha256` and every older copy of it, and leave everyone else's entries unchanged (A-096).
6. **Other places:** the Mac, the PC, and any custodian. For sealed data, the custodian also destroys the key.
7. **Verify** by repeating the scan in step 2, then write to the partner with what was deleted, where, when, and what class C treatment applied.

- **A request isn't closed until the drive and the cloud copy are both done.** If the drive isn't available, the status is `DELETION_PENDING` with a due date.
- **Deleted data must not come back.** The monthly check repairs a missing file from the other copy, and the export copies whatever the cloud holds. Either would silently undo a deletion. So both read the tombstones first and skip anything listed there. If the file in Git says a private record exists and it is missing or unreadable, for example because the restricted volume isn't attached, the export, the check and a restore stop (A-096).

**4. What is kept (A-096).** Two records:
- **The private record,** on your private restricted volume and never in Git: dataset and object IDs, their SHA-256 hashes, the jobs, dates, the reason category, the locations cleared, and the claims affected. No values, plots, file names that identify a person, or excerpts. If the agreement forbids keeping hashes, no private record is kept.
- **The file in Git,** `data_registry/deletions/<request_id>.yaml`: only the request ID, the status, the dates, the affected claims, and whether a private record exists.

**5. What happens to the evidence.** A result whose data are gone can't be re-run, so it can't stay a reproducible claim:
- each dependent claim becomes `EVIDENCE_WITHDRAWN`, with the tombstone ID;
- a bundle whose validation relied on it returns to `VALIDATION_PENDING`, and the matching capabilities are withdrawn from its capability record;
- if class C is `delete`, the bundle itself is withdrawn, and every customer or partner who received it is told.

**This is why the first reference vehicle shouldn't depend on one partner's revocable data** if there is a choice. The preregistration names the class C treatment of every dataset it uses.

**The export deadline.** Every authoritative result must be archived, in two copies, at least **14 days before the Free Trial ends**, and before any project, bucket or billing account is closed.

**Cost.** Downloading from Google Cloud is charged per GB (illustratively $0.12, so about $1.20 for a 10 GB job). It is priced in W before the job runs.

### 2e. External data: more vehicles, used without fooling ourselves (A-077)

**The goal:** find out whether Strathe works on vehicles, tanks, seas and logging systems it has never seen. More data does that only if it is **legally usable**, **has the right signals**, and is **kept unseen until the test is fixed**. A large pile of data that everyone has already looked at proves very little.

**What more data can and can't show:**
- **A model is validated only for its own vehicle.** Another team's BlueROV2 can't validate *our* BlueROV2 Heavy model. It can show that Strathe's **procedure** (ingest, split, calibrate, check, predict) works on another vehicle.
- **The unit is the vehicle, not the recording and not the source (A-080).** Forty dives by one AUV are one vehicle, and so are five archives of its missions.
- **How much a clean sweep shows:** if every one of V vehicles passes, the 95% lower bound on the pass rate is 0.05^(1/V):

  | Vehicles, all passing | 3 | 5 | 8 | 10 | 14 |
  |---|---|---|---|---|---|
  | Pass rate shown to be at least | 37% | 55% | 69% | 74% | 81% |

  And these vehicles aren't a random sample of all vehicles, so even that describes vehicles **like these**. The claim always lists them.

**First result of checking your list (20 Dec 2026).** The 25 entries are **18 new sources**, 4 that Strathe has already used, and 3 repeats of entries elsewhere on the list. I read documentation, licences, file lists and column names. I opened no data values and downloaded no dataset.

**Already used, so never confirmatory:**

| Your # | Source | Strathe's use so far | Licence found | What to do |
|---|---|---|---|---|
| 1 | Ocean Systems Lab BlueROV2 trajectories | **The reference dataset**: fitted, scored and held out by date many times | ⚠️ **None in the repository.** Its README calls it "opensource", which isn't a licence | `BLOCKED_RIGHTS` for anything outside the project until the authors give written permission. The full procedure is below (A-079) |
| 2 | `ViktorNfa/bluerov2_dynamics` | It does contain real data: KTH's Marinarium BlueROV2 Heavy, 3 recordings over 2 days, about 50 minutes, with motor commands and motion capture. Strathe fitted and scored all three (#96) | MIT, for the repository that holds the recordings; its text speaks of "software", so confirm that it covers them (A-081) | Keep as a development vehicle, and as **the first replacement for the reference dataset** (A-079). Use the ROS bags, not the repository's CSVs, as the existing example explains |
| 13 | OOI REMUS 600 | 45 log files used for Fin Steer; the last clean deployment has been scored | Reuse allowed with credit to NSF and WHOI | New deployments would be fresh data. On 12 Nov you said no new OOI downloads, so this needs your decision (#27) |
| 22 | 2025 ROV tether and motion capture | This is DFKI's dataset, already Strathe's tether pilot. **The missing link:** Zenodo, 10.5281/zenodo.17360027 | CC BY 4.0 (the article) | Development only |

**Repeats:** #23 is #3 (Oregon State, Year 4), #24 is #5 (Year 3), and #19 is #15 (MBARI, Cascadia). Each archive keeps its own registry record, as your list asks, but counts once.

**The 18 new sources, ranked by what they can do for Strathe.** "Actuators" is the deciding column: without the commands that caused the motion, a recording can't identify dynamics.

| Your # | Source | Vehicle type | Actuators documented? | Licence and access, as found | Use | Wave |
|---|---|---|---|---|---|---|
| 6 | NTNU multi-camera (MC-Lab, Trondheim Fjord) | ROV *Ariel*, **built on a BlueROV2 Heavy** | **Yes: PWM to 8 thrusters at 50 Hz** | BSD-3-Clause, declared on the dataset's own page; **scope to be confirmed (A-081)**; direct download | **Dynamics.** Six MC-Lab runs (about 36 minutes, 85 GB) have motion capture, which **is independent truth**. The other runs, and the fjord, have only NTNU's own estimate | **1**, the six motion-capture runs first |
| 3 | Oregon State Year 4: model identification (0.56 MB), autonomy (9.9 GB), wave flume (6.4 GB) | BlueROV2 family | To check | The repository's default is CC BY 4.0 unless noted; confirm on the entry | **Dynamics**, waves, station-keeping | **1**, smallest file first |
| 5 | Oregon State Year 3: docking (15.4 GB) | BlueROV2 family | To check; ROS 2 bags | As above | Docking and station-keeping regimes | **1** |
| 12 | Narwhal AUV (Bawah Air) | Student AUV, ArduPilot | To check: it includes raw MAVLink streams, which may carry servo outputs | MIT; direct download | Dynamics if servo outputs are there; otherwise ingestion | **1** |
| 14 | WHOI *Sentry* | Deep-sea AUV | **Yes: "thrusters, servos"** in its documentation, plus raw ROS bags | Some sets directly from MGDS; others on request; a possible 2-year hold | **Dynamics on a very different vehicle.** Its moving thruster-wings may need a vehicle model Strathe doesn't have | **2** |
| 25 | WHOI *Jason* | Work-class ROV | To check | On request | Dynamics if commands are included | 2 |
| 15 | MBARI Mapping AUV, Cascadia 2021 and 2023, two vehicle configurations | Survey AUV | To check: raw binary logs that must be decoded | CC BY 4.0 on the record I checked; confirm for each | Cross-mission and cross-configuration tests | 2 |
| 16, 17, 18 | MBARI Arctic 2022, Arctic 2017, Pescadero 2018 | Survey AUV | As #15 | Confirm for each | More missions for the same vehicles | 2, only if #15 decodes |
| 7 | KTH LoLo, Askö 2024 | AUV and service boat | Not documented | **I couldn't find the repository**; you have the link | Rendezvous and acoustic positioning, for Phase 6 | 3 |
| 4 | Sonar-based UUV dataset | BlueROV2 | Not documented | ⚠️ No licence in the repository | Navigation, with motion capture as independent truth. Ask for a licence first | 3 |
| 9 | AUV navigation in natural scenarios | Survey AUV | No | CC0 | Navigation and kinematics in lakes and sea | 3 |
| 20 | *Sentry*, Mid-Atlantic Ridge 2016 | Deep-sea AUV | No | Confirm on MGDS | Attitude and mission statistics | 3 |
| 10 | Girona caves | Diver-guided vehicle | No: **a diver moved it**, so thrust doesn't explain its motion | Not seen; confirm | Navigation only; never dynamics | 3 |
| 8 | AURORA, Autosub 6000 | Survey AUV | Not documented | Not checked | Long-survey navigation, CTD | 3 |
| 11 | Bremen scanning sonar | ROV | Not documented | ⚠️ **CC BY-NC: no commercial use** | **Excluded** unless the authors agree in writing | — |
| 21 | SeaClear | ROV | Yes, forces and torques | ⚠️ The nearest download I found (4TU, "SysID_ColROV") is **CC BY-NC-ND: no commercial use, no derived versions**. The Mini TORTUGA survey itself wasn't found | **Excluded** unless the authors agree in writing | — |

- **The honest headline:** of the 18, **three document actuator data today** (NTNU, *Sentry*, SeaClear), and **none is fully cleared yet**: NTNU's is the closest, needing one confirmation email (A-081). Several more (the Oregon State files, Narwhal, *Jason* and MBARI) may qualify once their channel lists are read.
- **Licence notes aren't legal advice.** "No licence" legally means all rights reserved, even on a public repository. An email to the authors usually settles it.

**The seven gates.** A source moves through them in order, and its registry record shows where it stands. Nothing skips a gate because it looks promising.

| Gate | What must be true | If not |
|---|---|---|
| **G1 Registered** | A record in `data_registry/sources/` with its owner, vehicle, version or commit, size, access route and citation | Not a Strathe dataset |
| **G2 Rights** | The licence text is saved. It allows commercial use, derived models, cloud storage and archive copies. **Its scope covers the data files (A-081).** Attribution wording is recorded | `BLOCKED_RIGHTS`: ask the owner, or drop it |
| **G3 Acquired** | Downloaded to the archive drive exactly as published, SHA-256 recorded, cloud copy made (A-084). Handled as untrusted: opened in its own folder, no scripts from it run, no pickled objects loaded | `ACQUIRE_FAILED` |
| **G4 Blind inspection** | `inspect_blind.py` lists channel names, types, message counts, rates, time spans, gaps and units. **It never shows a value, a plot or a statistic of a signal** | Values seen by a person make those sessions *used*, and that is recorded |
| **G5 Suitable** | The channels meet one of the use classes below | Moves to a lower class, or `UNSUITABLE` |
| **G6 Split and sealed** | Sessions are assigned to roles by a seed fixed in the preregistration, from metadata alone, and the sealed ones are encrypted **before** conversion | Development use only |
| **G7 Ready** | Converted, and Phase 1's identity, time and sufficiency checks pass on the unsealed sessions | The reasons go in the record |

**Does the licence cover the data? (A-081).** A repository can hold code and recordings under a licence written for code. Each record therefore has a `licence_scope`:

| `licence_scope` | Meaning | G2 |
|---|---|---|
| `explicit_data` | The licence or a statement by the owner names the data, or it is a data licence attached to the data record (CC BY, CC0) | Passes, if its terms allow our uses |
| `declared_on_dataset` | A software licence, declared on the page or repository that holds the data | **Passes for internal testing (A-085).** Outside use waits until the owner confirms in writing |
| `code_only` | It covers a repository whose data live elsewhere, or excludes them | Fails |
| `none` | No licence | Data published openly by their owners and already in use (the reference dataset) may be used for internal testing, by your decision (A-085). Anything new without a licence: fails. Outside use: fails |

- **NTNU today is `declared_on_dataset`.** The Hugging Face page that hosts the recordings lists `bsd-3-clause` as the dataset's licence, and so do its README files. But that repository contains no licence file, and the BSD text on the linked GitHub repository speaks of "software" in "source and binary forms". The intent looks clear. One email settles it: *"Does BSD-3-Clause cover the recorded data files, including commercial use and models derived from them?"*
- **The same question goes to KTH** (MIT, recordings inside the repository) and to Narwhal's owners (MIT, declared on the dataset page).
- **BSD's third clause** forbids using the owner's name to endorse a product without permission. Citing the dataset is fine; "validated with NTNU" in marketing isn't.
- **The record keeps** the licence text, the page address, the version or commit, the date it was read, and the owner's reply. A licence can change later; what we relied on is what the record shows.

**The reference dataset's missing licence (A-079).** This is a blocker, not paperwork.

**The rule: rights travel with the data.** Every dataset has a `rights_status`: `CLEARED`, `UNRESOLVED` or `REFUSED`. Every file, fit, bundle and claim takes the **worst** status among everything it was built from, worked out from the manifests.

| Status | Allowed | Not allowed |
|---|---|---|
| `CLEARED` | Everything its licence permits | — |
| `UNRESOLVED` | **Internal engineering and testing of any kind (A-085)**: development, calibration, studies, regression tests, comparing versions, in the cloud too | **Any use outside the project:** customer bundles, commercial claims, the README, investor or marketing evidence |
| `REFUSED` | Nothing new. Remove as the owner asks (§2d) | Everything else |

- "Allowed" here is the plan's rule for lowering risk, not a legal opinion. Without a licence, even internal use isn't formally granted, which is why the question has a deadline.

**What rests on this dataset today:**

| Item | Rests on it? |
|---|---|
| The reference calibration, its held-out scores, `LEGACY_REFERENCE` and `CLEAN_REFERENCE` | **Yes** |
| `calibration/calibrated_parameters_a1.yaml` | **Yes**; the file names the dataset |
| **The fleet's "true vehicle"** (`calibrated_parameters_fleet_truth.yaml`), and so every fleet, escort and communication result and policy trained on it | **Yes**, through the reference calibration |
| `sensor_noise/bluerov2_tank.yaml`, `disturbances/bluerov2_rollpitch.yaml` | **Yes** |
| Results quoted in `README.md` and `PROJECT_STATUS.md` from any of these | **Yes.** Phase 0 lists them. They need clearance, or removal, before the repository is public or shown to a customer |
| Physics verification, discretization, backend parity, and statistical tests on synthetic data (Phases 2 to 4 except the real reference fit) | No |
| The committed test files in `calibration/synth_test_data/`, which reuse the dataset's file names | Not copies: no value matches the recordings at full precision (checked 20 Dec 2026). Phase 0 records how they were generated, to rule out a dependence that a comparison can't show |
| The other vehicles in the "already used" table | No, but each has its own rights record |

**The timeline:**
1. **Before the first outside use, not now (A-085):** email the authors. Ask for written permission for commercial use, derived models, cloud processing and storage, and archive copies. Suggest a standard licence such as CC BY 4.0, which is easier to grant than a custom letter. **You send it.** For internal testing nothing is needed.
2. **Meanwhile:** engineering and testing continue as normal. Everything derived is marked `UNRESOLVED`, which only stops it leaving the project.
3. **Two clean baselines:** `CLEAN_REFERENCE` in Phase 0 as planned, and `CLEAN_REFERENCE_B` on the KTH Marinarium recordings with the same frozen procedure. B costs one more cloud job and turns the replacement into something already running. **It may wait until the first outside use is planned (A-085).**
4. **30 days after the email:** decide.

| Answer | What happens |
|---|---|
| Yes | The status becomes `CLEARED`, with the reply saved. Both baselines stay |
| Yes, with conditions | The conditions go in the record. If they exclude commercial use, treat it as a no |
| No | `REFUSED`: §2d's procedure runs, class C included, and the replacement takes over |
| **No reply** | It stays `UNRESOLVED`, and **the replacement takes over for everything that leaves the project**. Silence is never permission |

**Replacing the reference:**
- **Why KTH's recordings:** a BlueROV2 Heavy, motor commands, independent motion capture, and already used, so no fresh data are spent. **Its limit:** three recordings over two days, about 50 minutes, so its fit may be less certain. That is reported, not hidden.
- **The replacement needs clearance too.** KTH's MIT licence is on the repository that holds the recordings, and its scope isn't confirmed yet (A-081). Its email goes out with the reference dataset's. If KTH can't confirm either, nothing calibrated on real data leaves the project until the physical track (5f) produces a reference we own.
- **Why not *Ariel*:** it is worth more unseen, for P-5.6. The physical track (5f) produces data we own outright, and becomes the long-term reference.
- **What carries over:** claims about the *software and method* are re-run on the new reference and stand if they pass there. **What doesn't:** any number. The old scores aren't quoted next to the new ones as if they measured the same thing.
- **The procedure doesn't change** to make the new reference look good. Any change is an amendment that gives the reason.
- **The fleet's true vehicle** is rebuilt from the new reference. Policies trained on the old one stay internal, and are retrained before any outside claim.

**Data we already hold (A-082).** Owning a copy isn't a reason to skip the registry. Every dataset on the drive, the Mac and the PC gets a source record, starting at the gate its evidence supports:

| `source_id` | What it is | Rights | Use so far | Can be confirmatory? |
|---|---|---|---|---|
| `ref_tank_bluerov2` | Ocean Systems Lab (#1) | `UNRESOLVED` | Fitted and scored many times | No |
| `kth_marinarium` | KTH (#2) | Scope to confirm | Fitted and scored | No |
| `ooi_remus` | OOI REMUS (#13) | Reuse with credit | Fitted and scored | No |
| `dfki_tether` | DFKI (#22) | CC BY 4.0 | Pilot and tether studies | No |
| `solaqua` | SOLAQUA | CC BY-SA 4.0: check what share-alike asks of anything we distribute | Sensor-noise and session studies | No |
| `partner_a_flights` | **Partner flight logs,** BlueROV2 Heavy class, raw telemetry | **Internal testing permitted, by your decision of 22 Dec 2026 (A-085).** Outside use: `UNRESOLVED` | Every campaign has been assigned a role and ingested; the test campaigns were scored once, on 17 Dec 2026 | **No** |
| `partner_a_pool` | **Partner pool recordings,** same partner | **Internal testing permitted (A-085).** Outside use: `UNRESOLVED` | Fitted and scored; the final test is spent | **No** |
| `partner_b_survey` | A second partner's survey vehicle | **Internal testing permitted (A-085).** Outside use: `UNRESOLVED` | Lab studies | No |
| `public_other` | Every other public log on the drive | One record per dataset, from a walk of the folder | To list | Only if its history is empty |

- **Partner records are kept in two parts.** Git holds the ID, rights status and use history. The partner's name, session list, file names, counts and hashes are in the **private record** on the restricted volume, and Git holds only that record's SHA-256. The repository has been public before and may be again.
- **Each session gets its own identity:** the raw file's hash, a start time, the vehicle and configuration, its role, and every use. This is Phase 1's identity rule, applied to files we already have.
- **Converted copies count.** Segments, tracks and exports are listed under the raw file they came from, on every machine. Otherwise a deletion request (§2d) couldn't find them.
- **What the partner flights are good for:** development and stress-testing of the log pipeline, on a vehicle of the right type. They can't validate the reference vehicle, because they are used and their rights are open. If the partner agrees in writing, **new** sessions from the same vehicle would be the strongest confirmatory data available.
- **Order:** these records come before any new external source's.

**Use classes (gate G5):**

| Class | Needs | Can support |
|---|---|---|
| **D: dynamics** | Actuator commands or outputs with their mapping (order, direction, scale); attitude and rates; velocity or position good enough for Strathe's no-velocity route; real timestamps; a known vehicle configuration | Calibration and prediction tests |
| **N: navigation** | Motion states and sensors with real timestamps | Ingestion, time handling, sensor noise, estimator tests. **Never dynamics** |
| **E: environment** | Waves, currents, water properties | Disturbance models |
| **M: multi-vehicle** | Relative positions, acoustic messages | Phase 6 communication and rendezvous models |

- **An estimate isn't ground truth.** If a reference path was computed from the same sensors, it is labelled `estimated_reference`. Only an independent system (motion capture, a surveyed baseline) is `independent_reference`.
- **A commanded thrust isn't a measured one.** Each command channel records whether it is requested, applied or measured (2c's logged-as-applied rule).
- **One vehicle, one record.** Vehicles or configurations are never merged until their geometry, sensors and log format are confirmed identical.

**Keeping fresh data fresh:**
- **Sealing rule:** a source with at least 3 independent sessions (separate days or dives) has a third of them sealed, rounded up. With fewer, everything is for development, and no confirmatory claim can come from it.
- **Automatic checks may read values** only to return pass or fail against rules fixed in advance (for example "quaternions have length 1"). Their use is logged.
- **Reading a paper about the dataset is allowed,** and is noted, because published results can influence choices.
- **If a sealed source changes the procedure,** it becomes development data, and the next claim needs another fresh source.

**The study it all leads to (P-5.6), after the reference vehicle passes Phase 5:**
1. **Freeze** the whole procedure: code version, settings, thresholds, and the rule for initial vehicle descriptions. No tuning per vehicle, beyond the inputs a customer would supply.
2. **List the vehicles in advance (A-080): unique `vehicle_id`s, never sources.** The rules are fixed before any sealed session is opened:
   - **`vehicle_id` is one physical vehicle:** its hull, name or serial number. All its sources, archives and missions feed that one record.
   - **V is the number of distinct `vehicle_id`s** with at least one sealed class-D session.
   - **A `configuration_id`** marks a changed payload, thruster layout or ballast. Each listed configuration is calibrated and tested separately, but **the vehicle counts once, and succeeds only if every listed configuration does.** Two configurations of one vehicle never add 2 to V.
   - **If two sources might be the same vehicle** and the owner can't say, the claim is worked out both ways, as one vehicle and as two, and **the lower bound is reported**. Always merging them isn't safe: with two failures among five, merging the two failed ones would raise the bound from 19% to 25%.
   - **`design_id` is the vehicle's type.** *Ariel*, Oregon State's vehicle and any BlueROV2 Heavy are different vehicles of one design family. A design succeeds only if all its listed vehicles do.
   - **Vehicles used to develop Strathe are never in V,** even with new sessions: the reference tank vehicle, KTH's, the partners', DFKI's and the OOI vehicles already scored.
   - **V is fixed at preregistration.** A vehicle that later fails, diverges or is refused stays in V, and isn't a success. Vehicles that never reached G7 are listed with the reason, outside V.
3. **For each vehicle,** calibrate on its unsealed sessions, then predict its sealed ones once.
4. **Success for one vehicle,** fixed in advance: a `fit_status` of at least `FIT_CONDITIONAL`, prediction better than both the zero-motion and uncalibrated baselines on the declared axes, and errors inside the declared intervals at the promised rate.
5. **Report every vehicle on the list,** including failures, refusals and unsuitable data. "Strathe correctly refused" is reported separately, never counted as a success.
6. **The claim** is k of V vehicles **and** k_d of D designs, each with its exact lower bound, and every vehicle named. The first describes other vehicles like these. **A statement about other *types* of vehicle uses the design count.**

**Why counting sources would mislead.** Take five sources that come from only two vehicles, all passing. Counted as five, they would "show" a 55% pass rate. Counted correctly, they show **22%**. A procedure that works on just under 55% of vehicles would earn that false 55% claim about **30%** of the time, instead of the 5% the method promises.

**What today's list can support at best,** if every candidate qualified and passed:

| | Vehicles, V | Shown | Designs, D | Shown |
|---|---|---|---|---|
| Wave 1: *Ariel*, Oregon State, Narwhal | 3 | 37% | 2 (BlueROV2 family, Narwhal) | 22% |
| Waves 1 and 2: plus *Sentry*, *Jason* and two MBARI vehicles | 7 | 65% | 5 | 55% |

- This assumes that Oregon State used one vehicle across its two years, and that the two MBARI vehicles are of one design. Their records settle both.
- **So 18 new sources are at most about 7 usable vehicles on today's documentation.** That is a useful result, and a modest one.

**How generality may be worded (A-083).** Every outside statement uses this form, filled in from the ledger:

> *"With the procedure frozen, Strathe's calibration predicted unseen sessions for k of V vehicles (named), covering D vehicle designs. The 95% lower bound on the pass rate is X% for vehicles like these, and Y% across designs."*

- **Never as evidence of generality:** the number of datasets, sources, recordings, hours or gigabytes. "Tested on 18 datasets" isn't an evidence statement. Such counts may describe the *data inventory*, with their use class.
- **Ingesting a dataset isn't validating on it.** Reading a log format supports an ingestion claim only.
- **The bound assumes** independent vehicles that are a fair sample of the population named. These were chosen because their data are public, so the sentence always says "like these".
- Phase 7's script checks the wording (P-7.1).

**What this can't be allowed to do: delay the first vehicle.**
- **Now:** only the registry records, those for data already held first (A-082). Rights emails wait until the first outside use (A-085).
- **Wave 1** starts when Phase 1's exit gate passes, because the splitter is what keeps the data clean. **Wave 2** starts after the reference vehicle's Phase 2 fit is done; **wave 3** when Phase 6 or a sensor question needs it.
- **At most two sources are in progress at once,** and a source gets two working days of conversion effort before a decision to continue or park it.
- **New log formats or vehicle types** (such as *Sentry*'s moving wings) are features, so they stay behind the feature freeze (§2 rule 1). The data are kept, and the gap is recorded.

**Space and cost.** Wave 1's Oregon State files total about 31.6 GB without videos; NTNU's six motion-capture runs are about 85 GB, because each file includes five cameras; its whole collection is about 552 GB and isn't needed. Narwhal's size is recorded at G1. The archive drive has about 1.95 TB free. Raw external files stay on the drives. Only converted class-D sessions go to the cloud, in `strathe-data-open` if their licence allows it.

---

## 3. The deliverable: the Vehicle Model Bundle

| # | Section | Contents |
|---|---|---|
| 01 | Vehicle definition | Geometry, mass, inertia assumptions, CG/CB, thrusters, sensors; body and world frames declared separately, with the **world origin and datum**; units; environment assumptions |
| 02 | Calibration | Fitted, initial and **fixed** parameters (fixed ones under a separate contract); optimizer configuration; the **objective normalization record** (2b); every restart; the stationarity and curvature report; `fit_status` |
| 03 | Identifiability and uncertainty | Singular spectrum of the scaled, whitened Jacobian; weak and unidentified directions; the **influence analysis** (2d); parameter classification; intervals for reported parameters (marginal plus simultaneous); **predictive uncertainty**; the noise model (VAR filter, innovation covariances per regime); coverage results; the `uncertainty` status record |
| 04 | Validation | Dataset and split fingerprints, **the session partition (proper-training / conformal-calibration / sealed)**, the three metrics per axis and per preregistered region, cluster-level inference, the frozen envelope and its conformal certificate, `validation_status` |
| 05 | Load and compatibility contract | Loading interface; state, input and frame conventions (rotation matrices or quaternions internally; Euler only at declared interfaces); units; integrator and timestep limits; actuator model and inversion tables; current-frame convention; consuming backends and versions; **the golden suite version and the subsets each backend passed** (P-4.5) |
| 06 | Provenance | Source snapshot, lock file, input hashes, schemas, seeds, RNG key schema, simulator versions, output checksums |
| 07 | Evidence and permissions | Ledger claims passed, the capability record with structured support records (below), validity envelope, extrapolation warnings, data-rights record |

### Three statuses, with uncertainty split into method and predictive evidence
| Field | Values | Meaning | Decided in |
|---|---|---|---|
| `fit_status` | `FIT_FAILED` · `FIT_CANDIDATE` · `FIT_CONDITIONAL` · `FIT_ACCEPTED` | The numerical fit passes its **T1** gates (2e). Uncertainty is not part of this gate. | Phase 2 |
| `uncertainty.method` | `NOT_ASSESSED` · `EXPLORATORY` · `VALIDATED` | **Synthetic** evidence: the uncertainty procedure recovers its own declared uncertainty under the declared model and the P-2.9 mismatches, with the whole T2 family passing simultaneously (2d) | Phase 2d |
| `uncertainty.predictive` | `NOT_ASSESSED` · `EXPLORATORY` · `VALIDATED_FOR_SCOPE` | **Real-data** evidence: predictive intervals cover observed vehicle behaviour. `EXPLORATORY` comes from the conformal-calibration sessions (5e); `VALIDATED_FOR_SCOPE` only from the sealed set (P-5.3) | Phase 5 |
| `validation_status` | `VALIDATION_PENDING` · `VALIDATION_FAILED` · `VALIDATED_FOR_SCOPE` | Point predictions meet the independent real-data validation requirements for the preregistered scope | Phase 5 |

Passing synthetic coverage says the *estimator* behaves as designed under its assumptions; it says nothing about whether real water falls inside the intervals. Only `uncertainty.predictive` can support the customer sentence *"simulation prediction error is expected to fall within the stated interval"*.

**What each use requires:**

| Use | Required statuses |
|---|---|
| Internal exploratory experiment (incl. fleet) | `fit_status = FIT_ACCEPTED` + experimental flag; outputs carry a "validation pending" warning |
| Internal experiment that relies on predictive uncertainty | Above + `uncertainty.method ≥ EXPLORATORY` **and** `uncertainty.predictive ≥ EXPLORATORY`; both shown on every output |
| Customer claim about prediction accuracy | `FIT_ACCEPTED` + `validation_status = VALIDATED_FOR_SCOPE` |
| Customer claim that prediction error falls within stated intervals | `FIT_ACCEPTED` + `uncertainty.method = VALIDATED` + `uncertainty.predictive = VALIDATED_FOR_SCOPE` + `validation_status = VALIDATED_FOR_SCOPE` |
| Confirmatory fleet claim | `FIT_ACCEPTED` + `VALIDATED_FOR_SCOPE` (+ both uncertainty fields at their top value if the claim uses uncertainty) |

Expensive T2 studies therefore never become prerequisites for internal work.

### The capability record
**Core simulation capability** is the only ordered ladder:

| Level | Capability |
|---|---|
| S1 | Recorded-trajectory replay |
| S2 | Short-horizon prediction with teacher-forced attitude |
| S3 | Fully integrated 6-DOF prediction |
| S4 | Closed-loop vehicle-control simulation |

**Capabilities beyond the core are structured support records**, so "supported" is never universal:
```yaml
capability: shared_acoustic_network
status: experimental            # false | experimental | supported
scope:
  agent_count: 2
  topology: shared_medium
  propagation: constant_sound_speed
  geometry: transmission_time_positions
  backends: [stand_in]
  consumers: [fleet_env]          # supported only once P-6.15 passes
evidence: [P-6.7, P-6.8, P-6.9, P-6.10, P-6.15]
limitations: [multipath_not_modelled, doppler_not_modelled, moving_medium_not_modelled]
depends_on: [vehicle_instance>=1.0, packet_interface>=1.0]
golden_suite: {version: "1.0", subsets: [comms/lifecycle, comms/timing]}
validated_versions: {network_schema: "1.0", strathe: "<release>"}
```
Before any experiment starts, **preflight checks every capability it uses**: status, scope (e.g. agent count, backend, consumer), dependencies and golden-suite subsets. Anything outside the declared scope is refused before the job runs.

**Evidence** is a list of records, each naming the capability it supports:
- **Class:** synthetic · external real-data · controlled physical · HIL (interface and control behaviour, not hydrodynamics) · field.
- **Qualification:** exploratory · confirmatory · replicated.

Today's reference model honestly reads:
- **Core level:** S2.
- **Evidence:** S2 · external real-data · exploratory (F-23); S3 · synthetic · exploratory; physical: none.
- **Statuses:** fit to be re-scored; uncertainty method `NOT_ASSESSED`; predictive uncertainty `NOT_ASSESSED`; validation `VALIDATION_PENDING`.

---

## Phase 0: Ledger, baselines, data-use ledger, cloud foundation (start immediately)

None of this depends on the open decisions in §14, except the merge gate (#9).

- `proofs/LEDGER.md` (with tier and independence fields), with `prove_payload.py` and `prove_tether.py` registered. Hypothesis in dev dependencies; a `pytest -m proof` tier.
- **The plan itself:** this document committed, with its SHA-256 in the ledger; `proofs/PLAN_AMENDMENTS.md` started with A-001 to A-107; **P-0.1** checks the manifest headings; **P-0.2** tests `nearest_rank()` against hand-computed order statistics (n = 1, ties, q·n an exact integer, q = 0 and q = 1, and the exact rank of A-092) **and its input contract** (empty input, q outside [0, 1], NaN, ±∞, booleans and strings are all rejected), plus the banned-API lint rule.
- **Appendix A's script committed as `proofs/plan_calcs/coverage_power.py`**, with the other plan calculations alongside.
- **`CLEAN_REFERENCE_B` (A-079):** the same frozen procedure on the KTH recordings, so the reference can be replaced if its owners don't give permission. It may wait until the first outside use is planned (A-085).
- `LEGACY_REFERENCE` hashed. `CLEAN_REFERENCE` produced **as a Cloud Batch job** (`jobs/clean_reference.yaml`) from a tagged, pushed commit, in the pinned image.
- **The data-use ledger**, for every recording: automated fits and scores, **human inspection** (plots, summaries, notebooks), and model-selection, bound and threshold decisions. Only an empty history is confirmatory-eligible; uncertain history counts as *used*.
- `jobs/`, the merge gate, the resource-gate template.
- **The cloud foundation (§2c):**
  - **Projects:** `strathe-ci` and `strathe-studies`, with billing budgets, regional CPU quotas, the concurrent-job limit and the allowance: trial-lifetime while on the Free Trial (decision #17); and `strathe-store`, which holds the archive only. The working buckets are in the two compute projects (A-091).
  - **Spending enforcement:** the coordinators (Cloud Run with Firestore budget documents and atomic reservations), the dated price table, the watchdog (Cloud Scheduler, Cloud Run, `sa-watchdog`, `sa-watchdog-timer`, heartbeat alert), the spend records, VMs without external IPs, and the measured L_watch.
  - **The pinned toolchain:** `toolchain.lock`, and the lint that refuses unpinned images.
  - **The credential boundary:** the `strathe-agent` macOS user (or the no-human-credentials rule), the agent identity, and the approval-required studies trigger.
  - **Storage:** Artifact Registry, the buckets with their settings, and the BigQuery billing export.
  - **The archive (§2d), and its first step comes before everything else in Phase 0:** make and verify a cloud copy of what is on the external drive today (A-084), with your own login, which is revoked afterwards (A-094). It includes both partners' data, encrypted, before their data-rights records exist and before P-0.12 (A-095). Then the encrypted volumes, `scripts/archive_pull.py`, `sa-archive-open` and `sa-archive-restricted`, the monthly check and the restore test. **Once the two accounts exist, the first copy is checked again through them** (A-094): every object read back by the account that will own it, and compared with the manifest on the Mac, where restricted objects are decrypted with your keys (`sa-archive-restricted` can't decrypt). Reading everything back costs about as much as the uploads, plus retrieval and download per GB, so it is priced before it runs (A-076).
  - **Identity:** the service accounts and IAM bindings in the §2c table.
  - **Build:** a Cloud Build GitHub trigger reporting `strathe-t1`.
  - **Repo files:** `Dockerfile`, `cloudbuild.yaml`, `jobs/schema/`, `scripts/cloud_batch_runner.py`.
  - **Tests:** P-0.3 to P-0.16, including two uncached builds of one SHA (P-0.8), concurrent submissions and a lost create response (P-0.11), the data-access and cross-job tests (P-0.12), the VM, deadline and clean-up bounds (P-0.13), the archive with its restore test (P-0.14), and the rehearsed deletion (P-0.15).
  - **Scope freeze (A-070):** this list is the whole platform. Once P-0.3 to P-0.16 pass, a new cloud feature is added only if a failing claim, an incident or a blocked Stage 2–4 task needs it, by a numbered amendment naming that need. **The platform serves the first BlueROV2 Heavy model; it isn't a product of its own.**
  - **Phase 1 and the T1 calibration fixes don't wait for it.** They need only Cloud Build and `strathe-t1`. The coordinator, watchdog and studies project must be ready before the first T2 study, not before the first bug fix.
  - **First jobs:** the dataset upload jobs, for datasets whose rights allow cloud use.
- **Pinned environment and packaging** (`pyproject.toml`, `uv.lock`), brought forward from Phase 4 because every later run depends on it.
- **The Vehicle Model Bundle schema skeleton:** the seven sections and the status record, with fields typed and empty. Its structure is settled; contents arrive phase by phase.

- **The external-data registry (§2e),** records only: first the data already held (A-082), then one file per source from your list, with the licence decisions and scopes, and the rights emails. No downloads yet.

**The order of work (A-078).** Each step has one finish line. Steps on different tracks can run side by side.

| # | Track | Step | Done when | Waits for |
|---|---|---|---|---|
| 1 | Data | **Cloud copy of today's drive (A-084):** the `strathe-store` project and archive bucket, within the trial credit (A-090); per-partner keys; upload, read back, verify | Every file in `MANIFEST.sha256` verifies in the cloud copy, and a sample restores | A Google Cloud account (#17) |
| 2 | Data | Encrypted open and restricted volumes on the drive, ownership on | The agent account can't read the restricted volume, and every file still verifies | 1 |
| 3 | Data | Registry records, rights and use history for **everything already held** (A-082), then the external list; vehicle records | Every dataset has a rights status and scope, none is blank, and everything resting on the reference dataset is listed (A-079) | — |
| 4 | Repo | Commit this plan, `LEDGER.md`, `PLAN_AMENDMENTS.md` and Appendix A's script; store the audit it is based on with its SHA-256, since it isn't in the repository | P-0.1 and P-0.2 pass, with the lint in baseline mode (A-087) | — |
| 5 | Repo | `pyproject.toml`, `uv.lock`, `Dockerfile`, `toolchain.lock` | The image builds from a clean checkout | 4 |
| 6 | Cloud | The two projects, budgets, quotas, buckets and registry | Settings match §2c, checked by script | #17, #22 |
| 7 | Cloud | Cloud Build trigger and `strathe-t1`; the merge script | A PR without a green check on its head is refused | 5, 6, #9 |
| 8 | Repo | P-0.8: two builds of one commit, on different days | The digests are equal | 7 |
| — | | **Phase 1 and the T1 calibration fixes can start here** | | 7 |
| 9 | Security | The agent macOS account and the credential boundary | P-0.5 and P-0.9 pass | 6, #23 |
| 10 | Cloud | Coordinator, reservations and price table | P-0.3, P-0.4, P-0.6 and P-0.11 pass | 6, 7 |
| 11 | Cloud | Watchdog, deadline guard and resource sweep | P-0.10 and P-0.13 pass, and L_watch is measured | 10 |
| 12 | Security | Per-job runner accounts and tokens | P-0.7 and P-0.12 pass | 10 |
| 13 | Data | Archive export and restore test | P-0.14 passes | 2, 10 |
| 14 | Data | Deletion rehearsal with a synthetic partner | P-0.15 passes | 12, 13 |
| 15 | Science | `CLEAN_REFERENCE` as a cloud job, and `CLEAN_REFERENCE_B` (KTH, A-079) before the first outside use (A-085); the baselines hashed and archived | Both re-run from their manifests, and are on the drive and in the cloud copy | 8, 11 to 13 |

**If time gets short, the order protects the science:** steps 1, 3, 4, 5 and 7 unblock Phase 1. Steps 9 to 14 must be done before the first T2 study or partner upload (the encrypted first archive copy excepted, A-095), not before the first bug fix.

**Next after Phase 0:** Phase 1 (the splitter) and 2a (training-only preprocessing), because every later result depends on them.

**Exit gate:**
- All three baselines are hashed, and CLEAN_REFERENCE and CLEAN_REFERENCE_B come from cloud runs with complete manifests.
- The data-use ledger covers every dataset on the archive drive, with cloud permission recorded per dataset.
- The merge script refuses a PR without a green `strathe-t1` on its head.
- P-0.1 to P-0.16 pass: in particular, a result built on unlicensed data can't leave the project; everything the archive promises to keep is readable by an archive account, and a rehearsed partner deletion clears every copy and stays cleared; every existing dataset and every finalised result has two verified copies, and a restore from the drive alone has worked; no job can reach another job's inputs or outputs; no disk outlives its job unnoticed; neither the agent nor the submission accounts can read any dataset; a lost job-creation response never frees its reservation; every task stops at its deadline even with the watchdog paused; the same SHA builds to the same digest with a fully pinned toolchain; an agent cannot reach human credentials, edit the studies trigger or approve a job; concurrent submissions can't overspend the allowance; and the watchdog's cancellation latency has been measured.
- The Appendix A script runs to completion in Cloud Build with its defensive checks (A-036, A-040). Completion test: you can name exactly which code and data produced each reference result.

---

## Phase 1: Data trust (F-01, F-02, F-21 · STR-002/003/004)

### Identity: three levels, plus provenance
```
content_blob_id            bytes, deduplicated at storage
  └─ recording_instance_id      one logical recording
       └─ source_occurrence_id      one place it was found: path, campaign metadata, ingest time
```
- A hash match is a filter; a **byte comparison** decides.
- Identical bytes stay separate *instances* unless shown to be the same logical recording.
- Relationships are explicit: `identical_bytes`, `same_logical_recording`, `name_collision`.

**Every occurrence gets exactly one disposition:** `included_as(instance)`, `merged_into(instance, reason)` or `excluded(reason)`. The disposition table is part of the split manifest, so every occurrence can be traced to what happened to it.

### Time
- Source timestamps are kept, alongside a normalized timeline.
- Every timeline is labelled `OBSERVED` (real timestamps) or `NOMINAL` (tᵢ = i/f_s). `NOMINAL` can't see dropouts or drift, and gives no elapsed time between recordings.
- Time-block splits inside a `NOMINAL` recording are `EXPLORATORY`, with nominal gaps. Splits depending on gaps between recordings need `OBSERVED` timelines or declared session dates.
- A timestamp-quality report covers duplicates, non-monotonic stretches, gaps, jitter, resets and clock offsets. Its jitter and gap statistics also decide whether the 2c noise model may assume a regular grid.
- No timestamps and no rate → reject.

### Split manifest
Per instance: disposition and reason, **source row indices** and **timestamp boundaries** (with their label) per block, gap, rate, grouping key, and **session role** (proper-training, conformal-calibration, sealed; 5e), assigned by a preregistered random seed.

### Sufficiency: a preflight here, final identifiability in Phase 2
| Training preflight (P-1.7a) | Validation sufficiency (P-1.7b) |
|---|---|
| Maneuver variation per axis; sample counts per channel; sensor availability; dynamic coverage; flags for likely-insufficient axes. Optional screen: local sensitivity at the description's initial values, labelled `preliminary` | Group-level independence; enough prediction windows per horizon; coverage of the conditions and **regions** it will evaluate (5e); enough independent clusters (5c); **enough conformal-calibration sessions for the level sought** (5e); valid measurements across the horizon |

Single-recording time-block splits stay `EXPLORATORY`.

### Claims (all T1)
| ID | Claim | Kind |
|---|---|---|
| P-1.1 | **No silent loss:** every source occurrence has exactly one disposition; #occurrences = #included + #merged + #excluded | Tested property |
| P-1.2 | Blobs merge ⇔ bytes identical; instances are never merged by name | Tested property |
| P-1.3 | Disjointness at the sample and declared group level, including the three session roles | Tested property |
| P-1.4 | Gap ≥ G and durations ≥ D_min in `OBSERVED` seconds, or flagged `NOMINAL` | Tested property: 1, 10, 25, 50, 100 and 1000 Hz, jitter, dropouts, resets |
| P-1.5 | Fails closed: a valid split or a rejection | Tested property |
| P-1.6 | Same manifest → same split hash | Tested property |
| P-1.7a/b | Training preflight; validation sufficiency per axis, horizon and region | Tested property |
| P-1.8 | Membership integrity: membership depends only on the manifest's declared rules | Tested property |
| P-1.9 | **Registry (A-077):** every raw data file, **external or already held, on the drives, the Mac or the PC,** belongs to exactly one source record, and every converted copy names its raw file (A-082); every record has a status, a licence decision **with its scope (A-081)** and a hash; a job naming a source without a passed G2 is refused, except an internal job on a dataset already held as `UNRESOLVED` (A-079); no partner name, session list or file name appears in any tracked record | Tested property |
| P-1.10 | **Blind inspection (A-077):** on files with planted marker values, `inspect_blind.py` reports the right channels, counts, rates and gaps, and no planted value, extreme, mean or plot appears in its output, logs or error messages | Tested property |
| P-1.11 | **Sealed before seen (A-077):** changing any signal value changes no session's role; the sealing record is older than the first conversion of that source; reading a sealed session without the unseal procedure fails | Tested property |
| P-1.12 | **Vehicles counted once (A-080):** on a synthetic registry with one vehicle in several sources, two configurations of one vehicle, an unresolved possible duplicate, a development vehicle and two vehicles of one design, the preregistration tool returns the correct V and D, and for the possible duplicate reports the lower of the two bounds; adding another source for a listed vehicle changes neither; a vehicle with one failing configuration isn't a success | Tested property |

**Exit gate:** all pass, and the reference re-split's differences from CLEAN_REFERENCE are explained.

---

## Phase 2: Calibration integrity (F-03, F-04, F-22 · STR-005/006/009)

### 2a. The train-only preprocessing boundary (fixes F-22)
```
raw ─► split manifest (frozen) ─┬─► proper-training rows ─► training-only preprocessing ─► fit ─► θ
                                ├─► conformal-calibration rows ─► calibration only (5e), never the fit
                                └─► sealed rows ─► validation-only processing (may use θ) ─► metrics
```
| Quantity | Allowed source |
|---|---|
| Sensor noise, delays, smoother σ, the VAR filter, **any** data-derived statistic | The proper-training rows in the manifest. A whole-recording summary is reused only if the entire recording is proper-training; otherwise it is recomputed from permitted rows |
| Calibration parameters | Proper-training rows |
| Envelope threshold and predictive-interval scale | Conformal-calibration sessions (5e) |
| Manufacturer or lab specs | External, versioned spec |
| Held-out anchors, evaluation scaling | Validation procedure (θ plus held-out rows) |
| Final metrics | Sealed rows |

Every preprocessing artifact records the recording IDs and row ranges it was computed from.

**P-2.3 Adversarial isolation (T1).** With the manifest frozen, perturb held-out measurements (calibration and sealed), ingest metadata, held-out-derived noise, and timestamps and channel values within held-out rows, singly and jointly. θ and every training-side artifact must stay bitwise identical. **Strongest form:** the training pipeline runs in a separate process given a materialized proper-training-only dataset, so held-out rows are absent from its view. A reverse test checks that held-out changes alter only calibration and validation outputs.

### 2b. Numerical stationarity and curvature

**Parameter coordinates.**
- **Fixed parameters** (zero-width bounds or held by spec) are removed from the optimization coordinates and from every diagnostic. They live under the fixed-parameter contract in bundle section 02.
- **Bounded free parameters:** zᵢ = (θᵢ − ℓᵢ)/(uᵢ − ℓᵢ).
- **One-sided or unbounded parameters:** zᵢ = θᵢ / sᵢ, with a declared typical scale sᵢ (prior scale, else |θ₀ᵢ|, else 1 in SI units), recorded.

**The normalized objective: one definition for every diagnostic.**

Parameter scaling alone isn't enough: multiplying the objective by 1,000 multiplies its gradient and Hessian by 1,000 without moving the optimum, so a fixed tolerance means nothing until the objective's scale is pinned.

- **Three quantities, kept separate (A-015):**

  | Quantity | Definition | Used for |
  |---|---|---|
  | `chi2_data` | χ²_data = Σₜ ‖r̃ₜ(θ)‖², the **whitened innovations** of 2c | Measurement fit quality |
  | `prior_penalty` | f_prior(θ) ≥ 0, the prior or regularization term | Reported on its own; never counted as data |
  | `normalized_optimization_objective` | f̃_opt(z) = (½χ²_data + f_prior) / s_f | The objective the optimizer minimizes, and **every numerical diagnostic** |

  f̃_opt is **not** a reduced χ². A prior penalty is not an independent measurement residual, so f̃_opt = χ²_data/m_data + 2f_prior/m_data, and nothing is assumed about its expected value.
- **Scale:** s_f = ½·m_data.
  - **m_data is defined exactly (A-016, renamed by A-030):** the number of whitened scalar innovations that actually enter χ²_data, counted **after** removing invalid or masked rows, the first p rows of each segment (VAR lag initialization), and excluded or merged channels (2c step 6).
  - m_data is computed from the frozen noise model and the split manifest, recorded in the bundle, and depends on neither θ nor the cost value.
- **The data-fit statistic, reported separately (A-035, A-042):**
  - **Reduced χ²** = χ²_data / (m_data − p_eff).
  - **It is a conditional plug-in diagnostic.** It is conditional on the fitted noise model (VAR or state-space parameters and innovation covariances), which was estimated from the same training residuals.
    - p_eff counts only the degrees of freedom consumed by the vehicle parameters, not those consumed by estimating the noise model.
    - Estimating the noise model lets the whitening adapt to the residuals, which tends to make χ²_data smaller, so the reduced χ² is biased **low**.
    - m_data − p_eff is therefore **not** an exact degrees-of-freedom count, and the bundle never calls it one.
  - **Effective parameters:** p_eff = tr(A_F M⁺ A_Fᵀ), with M = A_FᵀA_F + H_prior,F.
  - **A local linear-Gaussian approximation,** evaluated at θ̂ with the Jacobian frozen there. It assumes Gaussian whitened innovations and a quadratic prior, and the bundle labels it `p_eff (local linear-Gaussian)`.
  - **Active constraints:** A_F and H_prior,F keep only the free coordinates.
    - Coordinates at **strongly active** bounds are removed: locally they cannot move, so they consume no degree of freedom.
    - **Weakly active** coordinates are kept. This is conservative, since it gives a slightly larger p_eff.
  - **Singular M handled explicitly (A-042):**
    - **H_prior,F must be positive semidefinite.** Its eigenvalues are checked (≥ −10⁻¹²·‖H_prior,F‖); a violation is an error in the prior, not something to absorb.
    - **M⁺ is a thresholded Moore–Penrose pseudoinverse.** Eigenvalues of M below ε_rel·λ_max(M) are treated as zero (default ε_rel = 10⁻¹⁰). The **numerical rank** and the **cutoff** are recorded.
    - A direction that neither the data nor the prior constrains contributes 0 to p_eff, because the fit consumed nothing there. This is consistent with the unidentified, non-influential directions that 2d allows to remain.
    - **Stability check:** p_eff is recomputed at 100·ε_rel. If the two values differ by more than 0.5, p_eff is reported as `unavailable`, and so is the reduced χ². No value is manufactured.
  - **Expected values,** under the same approximation and conditional on the noise model: E[χ²_data] ≈ m_data when parameters are **known**, and ≈ m_data − p_eff after they are **fitted**.
  - **Calibrated reference distribution (T2, a Cloud Batch job):** a parametric bootstrap of the **complete** procedure.
    - Each replicate simulates data from θ̂ and the fitted noise model, then refits θ **and** the VAR (or state-space) parameters **and** the covariances, and recomputes χ²_data. 200 replicates.
    - The observed χ²_data is reported with its nearest-rank position in that distribution.
    - This, not m_data − p_eff, is the calibrated way to judge it.
  - **Too few degrees of freedom:**
    - If m_data − p_eff ≤ 0, the reduced χ² is reported as `undefined`, never as a number.
    - If m_data − p_eff < ν_min = **max(10, 10·p_eff)** (preregistered; the absolute floor stops a tiny p_eff from making the rule meaningless), it is flagged `insufficient_dof`.
    - Either case fails the data-integrity gate (2e), so the fit cannot be `FIT_ACCEPTED`. The Phase 1 preflight (P-1.7a) is designed to catch this before any fit runs.
  - A reduced χ² far from 1, or an extreme position in the bootstrap distribution, is evidence against the noise model or the dynamics (see the discrepancy check, 2c). It is a diagnostic, not a gate on its own.
- **Edge cases:**
  - *Zero residual or exact fit:* s_f is a count, so f̃_opt = 0 is well defined; nothing divides by the cost.
  - *Noiseless synthetic data (P-2.4):* whitening uses the declared nominal σ from the noise model, so m_data and s_f are unchanged.
  - *Legacy unweighted objectives:* whitened by declared per-channel σ_ref before normalizing.
  - v5's option of normalizing by the cost at the initial point is **removed**: a near-zero initial cost would inflate every gradient.
- **One implementation:** a single `normalized_objective()` is used by the projected gradient, the Hessian, curvature tolerances, witness confirmation, restart comparison and the noise-floor estimate.
- **P-2.10, stated precisely:** two implementations of the **same mathematical objective** must give identical verdicts:
  - **(a) Objective scaling:** if the raw objective becomes f′ = c·f (c > 0), its normalizer becomes s_f′ = c·s_f. Then f̃_opt is unchanged, and every verdict must be too. Scaling f alone, without s_f, legitimately changes f̃_opt; the test does not claim otherwise.
  - **(b) Parameter units:** a change of parameter units, with the 2b scales transformed to match.
  - **(c) One path:** every diagnostic calls `normalized_objective()`.
- **Computational noise floor ε_f:** the objective comes from ODE integration with substeps, so it carries rounding and discretization noise. ε_f is estimated in f̃_opt units by the ECnoise difference-table method (Moré and Wild, 2011) along random directions, and reported.
- **Tolerances in these units:**
  - **Cost-equivalence tolerance (preregistered):** two restarts are cost-equivalent when \|Δ(2f)\| ≤ 1, i.e. \|Δf̃_opt\| ≤ 1/m_data. This is an **engineering tolerance**, not a significance threshold. It assumes the same data, noise model and prior, and that a difference below one χ²-unit is too small to prefer either solution on fit alone.
  - **Newton decrement (A-017):** ½·gᵀH_F⁻¹g on the free subspace, reported **only when H_F is positive definite** (λ_min(H_F) > τ_H). Otherwise it is reported as `unavailable`, with the reason (singular or indefinite). It is never an input to a verdict.

**First order (every restart, T1, cheap).**
- Projected-gradient residual G_α(z) = (z − Π(z − α∇f̃_opt(z))) / α, where Π projects onto the bounds; reported as ‖G_α‖∞ ≤ τ_g, with α and τ_g stated.
- Jacobian method, FD step, active bounds, termination reason, cost history.
- **Gradient reference:**
  - an **analytic (SymPy-generated) or autodiff gradient** where practical; this is the independent reference;
  - otherwise a central-difference recomputation at a different step, labelled a **step-sensitivity check**.
  - Disagreement beyond tolerance → `UNKNOWN`.

**Second order: T1 on the selected restart, T2 on runners-up within 1/m_data of its cost, T3 on every restart.**

1. **Active set and multipliers.** Identify active bounds and their numerical KKT multipliers λᵢ.
   - Strongly active (λᵢ > tol_λ): dᵢ = 0.
   - Weakly active (\|λᵢ\| ≤ tol_λ): dᵢ ≥ 0 at a lower bound, dᵢ ≤ 0 at an upper bound.
   - Inactive: dᵢ free.

   This defines the **critical cone K**. The constraints are linear, so the relevant Hessian is the objective's own, H, of f̃_opt.
2. **Hessian.** Built from finite-difference Hessian–vector products of f̃_opt in z. Gauss–Newton is PSD by construction and can't reveal saddles. Numerical uncertainty τ_H is estimated by repeating at two FD steps. Weak directions are **never** excluded.
3. **Superset test.** Let S be the subspace with strongly active coordinates fixed. Since K ⊆ S: if λ_min(H_S) ≥ −τ_H, there is **no negative curvature on K** within resolution.
4. **Feasible-witness search** (only when λ_min(H_S) < −τ_H):
   - **(a) No weakly active bounds:** K = S, so the most negative eigenvector is a candidate.
   - **(b) Weakly active bounds present:**
     1. Project each eigenvector with eigenvalue < −τ_H, and its negation, onto K (clip the sign-constrained coordinates), renormalize, and evaluate dᵀHd.
     2. Run a projected local search minimizing dᵀHd over {d ∈ K, ‖d‖ = 1} from those starts plus 20 random feasible starts.
     3. Any d with dᵀHd < −τ_H is a **candidate**. The search is documented; it is not exhaustive, since an exact check is a copositivity problem.
5. **Confirmation on the actual objective.** An estimated Hessian can produce a false negative direction, so no candidate is believed until f̃_opt itself confirms it.
   - **Steps:** a geometric grid h_j = h_max·2^(−j), j = 0…5. h_max is the largest step ≤ h_cap (declared, default 0.05 in z) that keeps z + h_j·d inside the bounds for every j.
   - **Evaluate:** the observed change Δf̃_opt(h_j) = f̃_opt(z + h_j·d) − f̃_opt(z).
   - **Fit** the second-order model Δf̃_opt(h) ≈ a·h + b·h² by least squares over the grid. Here a estimates ∇f̃_optᵀd, which may be slightly positive along weakly active directions; b estimates ½dᵀHd.
   - **Confirmed `negative_curvature` only if all hold:**
     1. **Feasible:** d ∈ K and every evaluated point is inside the bounds.
     2. **Decrease:** Δf̃_opt(h) < 0 at the larger steps.
     3. **Beyond noise:** min_j Δf̃_opt(h_j) < −10·ε_f.
     4. **Quadratic, consistent across steps:** b < 0, keeping its sign when the largest or the smallest step is dropped, and within a factor of 2 of ½dᵀHd.
     5. **First-order residual accounted for:** \|a\| is within the first-order tolerance.
   - **If the decrease is real but scales linearly** (\|a\| beyond tolerance, b not significant), the restart **fails first order** (`first_order_stationary = false`), not curvature. It is rejected either way, but for the right reason.
   - A confirmed witness gives a **feasible point with lower cost**. That is hard evidence the restart is not a local minimum, and the optimizer can restart from it (T2 option).

| Result | Class | Treatment |
|---|---|---|
| λ_min(H_S) ≥ −τ_H | `no_negative_curvature_detected` | Eligible for `FIT_ACCEPTED` |
| A witness confirmed by step 5 | `negative_curvature` | Restart rejected |
| Negative curvature in S, but no candidate confirmed by step 5 | `inconclusive` | At most `FIT_CONDITIONAL` |

These are numerical evidence, never a global-optimality certificate.

**Selection rule:**
1. Rank first-order-stationary restarts by f̃_opt.
2. Run the T1 curvature check on the cheapest.
3. If it is `negative_curvature` (or fails first order in step 5), move to the next; each checked restart is recorded.
4. The first restart not rejected is exported, and its curvature class caps `fit_status`.
5. Every restart is kept in the bundle.
6. If none qualifies: `FIT_CANDIDATE`, written as `candidate_not_converged.yaml`.

Separate fields, never merged: `scipy_success`, `first_order_stationary`, `gradient_reference`, `curvature_class`, `restart_stable`, `parameter_identifiable`, `physically_plausible`.

### 2c. Identifiability and the noise model

**The noise model, in a fixed estimation order** (feasible generalized least squares):
1. **Sampling.** The VAR needs a regular grid.
   - Each recording is cut into **segments** at gaps and resets (Phase 1 report), on its declared timeline.
   - Asynchronous channels are resampled to a common grid by a declared interpolation. The VAR then absorbs the correlation the interpolation induces, and this is recorded.
   - If jitter or gaps exceed the Phase 1 thresholds, use the **continuous-time state-space branch** (specified below, verified by P-2.11b) instead of steps 4–7. A generic discrete-time Kalman filter is not an irregular-time model; the branch below is.
2. **Initial fit:** θ̂⁽⁰⁾ with diagonal per-channel σ, on proper-training rows.
3. **Residuals:** eₜ = yₜ − ŷₜ(θ̂), per segment.
4. **Joint VAR:**
   - Fit eₜ = Σⱼ₌₁ᵖ Aⱼ eₜ₋ⱼ + εₜ, pooled across segments by conditional likelihood. The first p samples of each segment are lags only, and the filter never crosses a segment boundary.
   - The order p is chosen by BIC.
   - **Stability:** every root must lie inside the unit circle; otherwise drop to a lower order, and record it.
5. **Innovations:** ε̂ₜ = eₜ − Σ Aⱼ eₜ₋ⱼ.
6. **Innovation covariance, per regime:**
   - Ledoit–Wolf shrinkage on the **innovations**, not on the raw autocorrelated residuals. Treating those as independent samples would count the temporal correlation twice.
   - A regime is a declared function of state and command (e.g. speed bins), never of the residuals.
   - **Conditioning:** eigenvalues floored at ε_Σ·λ_max before the Cholesky factor L_g. Linearly dependent channels are merged or dropped, and recorded.
   - Derived channels that are deterministic functions of others are flagged and excluded, so a raw channel and its derivative aren't counted twice.
7. **Whitening, the same operator on residuals and Jacobian:**
   - r̃ₜ = L_g⁻¹ (eₜ − Σ Aⱼ eₜ₋ⱼ)
   - J̃ₜ = L_g⁻¹ (Jₜ − Σ Aⱼ Jₜ₋ⱼ)

   using the regime g of time t.
8. **Refit:** θ̂⁽¹⁾ with the whitened objective. Steps 3–8 repeat at most a declared number of times (default 2), each iteration recorded. The filter and covariances are then **frozen** for all diagnostics, and they define m_data in 2b.

**Irregular sampling: the continuous-time state-space branch (A-041).**
- **Model:**
  - **Noise state:** dx = F x dt + G dw, where w is Wiener noise with intensity Q_c. A multichannel continuous-time AR (CAR) model is the default; its order is chosen by BIC on training residuals.
  - **Measurement:** eₖ = H x(tₖ) + vₖ, with vₖ ~ N(0, R).
  - **Stability:** F must be stable (all eigenvalues with negative real part), checked.
- **Discretization at the actual interval:** for each interval Δtₖ = tₖ − tₖ₋₁:
  - Φ(Δtₖ) = exp(F·Δtₖ);
  - Q(Δtₖ) = ∫₀^Δtₖ exp(F s) G Q_c Gᵀ exp(Fᵀ s) ds, computed exactly by **Van Loan's matrix-exponential method**.

  Both depend on Δtₖ. A fixed-step discretization is never used.
- **Filter and innovations:**
  - Innovations νₖ = eₖ − H x̂ₖ|ₖ₋₁, with covariance Sₖ = H Pₖ|ₖ₋₁ Hᵀ + R.
  - **Whitened innovations:** r̃ₖ = Lₖ⁻¹ νₖ, where Sₖ = Lₖ Lₖᵀ (Cholesky).
- **The same transform on the Jacobian.** For fixed noise parameters the innovations are a linear function of the residual sequence. So J̃ is obtained by running **the same filter** (the same Φ, Q, gains and Lₖ, with zero initial state) on each Jacobian column treated as a measurement sequence, and whitening with Lₖ.
- **Segments and missing data:**
  - The filter is **reinitialized at every segment start** (gap or reset) from the stationary covariance P∞, so no state propagates across gaps.
  - At a time with a **missing** channel, the measurement update uses only the available rows of H and R. Only the available scalars produce innovations.
  - A time with **no** valid measurement gets a time update only.
- **m_data accounting:** the number of whitened scalar innovations actually produced, after:
  - masked and missing measurements;
  - excluded or merged channels;
  - any declared initialization exclusions. The default is none, because the stationary initialization gives an exact likelihood from the first sample.
- **Parameter fit and refit:** the noise parameters are fitted by maximum likelihood on proper-training residuals, then θ is refitted with the whitened objective, as in steps 2–8.

**The VAR is a noise model, not a licence to whiten away wrong physics (A-018).** Residuals can contain systematic model error, such as a missing actuator lag or an unmodelled hydrodynamic term. A VAR can absorb that structure and make the innovations look white while the dynamics are wrong. So two checks run on proper-training data after step 8:
- **Discrepancy check (A-018; validity rebuilt by A-038 and A-045):**
  - **The question:** can declared physical features predict a channel's residual beyond what noise allows? A residual that motion or control input can predict is not sensor noise.
  - **Cross-fitted residuals (A-045).** The residuals tested are never in-sample.
    - Proper-training sessions are split into K folds **by session** (default K = 5; leave-one-session-out if there are 5 or fewer sessions).
    - For each fold, θ is fitted with the full 2b pipeline (restarts included) on the other folds, and residuals are computed on the held-out fold. The noise model (VAR or state-space, with its regimes) is fitted on the same training folds and applied, frozen, to the held-out fold.
    - **Why:** an in-sample fit is pulled toward its own data, so in-sample residuals are mechanically shaped by the same features the check then uses. A session's cross-fitted residual has never been seen by the fit that produced it.
    - **Cost:** K extra calibrations per check, once. The permutations act on residuals already computed, not on the vehicle fit.
  - **Each fold is tested on its own, then the folds are merged (A-051).**
    - **Why pooling wasn't valid:** every held-out residual is out-of-sample, but the pooled collection is not jointly exchangeable. Fold 1's residuals depend on folds 2–5 through θ̂₋₁, fold 2's on folds 1 and 3–5, and so on. v7.2 rotated segments independently across that pooled set, which had no exact justification.
    - **Exactness within a fold, conditionally:** given the training folds' data D₋ₖ, the model θ̂₋ₖ, its noise model and its model-simulated features are fixed. Sessions are independent, so fold k's data are independent of D₋ₖ. Under H₀ and A_CI, rotating fold k's own segments is then an exact randomization test, **conditional on D₋ₖ**.
    - **The within-fold statistic:** the ridge model is fitted and cross-validated inside the fold only: leave-one-session-out if the fold has ≥ 2 sessions, otherwise 5 contiguous blocks. It never uses another fold's residuals, which would bring the dependence back. Folds are formed so that each has ≥ 2 sessions where possible.
    - **Merging:** the fold p-values p_{k,c} are valid but dependent. They are merged per channel by **p_c = min(1, 2·mean_k p_{k,c})**, which is valid under **any** dependence (Rüschendorf, 1982; Vovk and Wang, 2020). Holm then runs over the merged hypotheses. A missing term in the model class shows up in every fold, which this merge rewards. A preregistration may instead choose K·min_k p_{k,c} when sessions differ so much that a discrepancy could appear in one fold only.
    - **Keeping Holm reachable:** with m = 6 channels and two checks, the smallest Holm threshold is 0.05/12 ≈ 0.0042. The merged p can only get below it if the mean fold p is ≤ 0.0021. So B_max rises from 1,000 to **2,000**: the smallest fold p becomes ≈ 0.0005, and one fold can sit at 0.0084 while the others are at their floor (Appendix A).
    - **The alternative design (decision #24):** a fourth session role D, **diagnostic sessions**, excluded from every vehicle and noise-model fit. The model is fitted on P, and the test runs once on D, with no merge. It is cleaner but costs sessions, so it is preferred when sessions are plentiful.
  - **Parameter error makes a residual predictable even when the physics is right (A-051, A-054).** θ̂₋ₖ ≠ θ, so the held-out residual contains f(θ) − f(θ̂₋ₖ), which is a function of the features. With enough data, the test would detect *parameter* error, which is not what it is for. So:
    - the effect-size condition becomes R²_c > R²* + ρ_c, where ρ_c is the share of the channel's innovation variance that parameter uncertainty explains (computed in the noise-floor block below);
    - significance alone never flags;
    - P-2.12 runs the real estimation, so its false-flag rates include this effect.
  - **The tested series: standardized innovations.** u_{t,c} = ε̂_{t,c} / σ̂_{g(t),c}, the cross-fitted VAR innovation of channel c divided by its standard deviation in regime g(t). In the state-space branch: νₖ,c / √(Sₖ)_cc.
    - **Channel identity is kept.** Whitening across channels (L_g⁻¹) would mix them and lose which physical output carries the discrepancy. Contemporaneous cross-channel correlation stays in place, and shifting all channels together preserves it.
    - **Per-regime standardization** removes variance that legitimately changes with the operating condition. Without it, a correct but heteroscedastic noise model would look like dependence on the features.
    - **Under H₀ and a correct noise model, the standardized innovations are i.i.d. in time.** That is the noise model's own assumption, and it is what makes an exact test possible below.
    - Regressions of the raw residuals are kept as an exploratory display only. Raw residuals are autocorrelated, so no shift test on them can be exact.
  - **Dependence horizons, defined exactly (A-051).** v7.2 used ℓ_dep without defining it. Every quantity here is preregistered, and P-2.13 checks it.
    - **τ_η, the measurement-noise decorrelation time,** from the floor data (A-039, A-054): the first lag at which every channel's noise |ACF| is below 0.1.
    - **H_est, the state estimator's memory.** Anywhere in this check, a state estimate at time s comes from the declared causal estimator **restarted from a fixed prior at s − H_est**, so it uses only measurements in [s − H_est, s].
      - Memory is then finite by construction, not merely decaying.
      - H_est defaults to 5 × the estimator's slowest closed-loop time constant. Its agreement with the full estimator on P data is checked for accuracy, not for validity.
    - **H_ctrl, the controller's memory.** A simulated controller starts from declared, deterministic internal states (zero integrators, setpoint-based references), never from logged ones. Logged controller states are functions of measurements over an unbounded past. A controller whose state can't be initialized this way isn't simulated.
    - **Logged closed-loop commands: the full transitive dependency (A-058).** v8 defined H_ctrl but checked logged commands only by their own timestamps. A logged command can carry information from everything its controller ever measured: an integrator's memory is unbounded, and a filter's is long.
      - M(f, s) is the set of **every** measurement time that enters feature f's value at time s, directly or through the controller. For a causal controller it is (−∞, s_last(s)], where s_last(s) is the latest measurement the controller had used when it computed the command.
      - s_last comes from the controller's **logged input timestamps**, never from the command's own timestamp, because of computation latency and buffering.
      - **Pointwise admissibility** needs max M(f, s) < min D(t) − τ_η, i.e. the *latest* contributing measurement must be old enough. Unbounded memory *into the past* doesn't break this, but a wrong s_last does.
      - **Not reconstructable means not admissible.** If the controller isn't known to be causal, its input timestamps weren't logged, or the logged commands were smoothed or filtered in post-processing (which can look ahead), the feature is rejected. If that leaves the primary set empty, the channel is `not_assessed`.
      - **Unbounded memory is why these features stay `approximate`.** A later command can contain noise from an earlier residual, and rotation can pair the two. P-2.12 measures that effect with a PID controller that has an integrator.
      - **The residual uses the logged commands too,** as inputs to its prediction. The plant received the same commands, so their noise content cancels to first order and reaches the residual only through the initial-state error. This assumes the commands are logged **as applied**. If only requested commands are logged, the actuator model must map them to applied ones, and that mapping is itself part of what the check tests. The variance diagnostic (4) catches the remaining second-order effect.
    - **D(t), what the residual at t depends on:** every measurement time that enters it, **including the estimator window behind its initial state**.
      - A one-step residual using the estimated state at t − 1: D(t) = [t − 1 − H_est, t − 1] ∪ {t}.
      - A simulation residual from window start t_w: D(t) = [t_w − H_est, t_w] ∪ {t}.
      - v7.2's {t − 1, t} and {t_w, t} left the estimator window out.
    - **E(s₀), what a model-simulated feature depends on:** [s₀ − H_est, s₀], the estimator window behind the simulation's initial state at s₀. The simulation itself uses only setpoints, the deterministic controller state and the cross-fitted model.
    - **The admissibility rule for model-simulated features:** a residual at t is tested only if **min D(t) > s₀ + τ_η**, so its measurements are separated from the simulation's by more than the noise decorrelation time. Residuals closer to the segment start form the burn-in and are dropped.
    - **Process disturbance:** simulated features contain no process noise. The true state at s₀ depends on disturbances before s₀, which are independent of those inside any tested residual's span (assumption N3).
  - **Feature admissibility (A-045).** Each feature is declared in one class, and a checker (P-2.13) refuses any feature without one.
    - **`exogenous`:** a series that, under H₀, is independent of the **whole** residual noise series. Allowed sources:
      - the mission plan, setpoints and open-loop command schedules;
      - known external inputs;
      - **model-simulated features:** states and commands obtained by simulating the cross-fitted vehicle model (with the closed-loop controller, if its law is known) driven by the setpoints, from an initial state estimated at s₀. Admissible under the rule above (min D(t) > s₀ + τ_η); residuals in the burn-in are dropped.
    - **`lagged_measured`:** anything computed from measurements, including the closed-loop commands actually logged, which are functions of measurements.
      - D(t) is as defined above, including the estimator window behind the residual's initial state. For a logged command, "every measurement time it uses" means its complete transitive dependency M(f, s), not its timestamp (A-058).
      - A measured feature value is admissible for residual time t only if every measurement time s it uses satisfies **s < min D(t) − τ_η**, where τ_η is the measurement-noise decorrelation time from the floor data (A-039).
      - That makes each feature value independent of the noise in the residual it is paired with. It does **not** make the feature *series* independent of the residual *series*: a later feature can contain noise from an earlier residual. Rotation can pair those two, so results using `lagged_measured` features are labelled `approximate` (below).
    - **Forbidden:** contemporaneous measured quantities (|u|, |v|, |w|, p, q, r as measured at t), and anything computed from measurements inside D(t) widened by τ_η. v7.1's feature list included them.
      - **Why they are forbidden:** the measurement noise in a measured velocity enters both the feature and the model prediction inside the residual. They are then correlated even when the physics is exactly right. That errors-in-variables artefact would be flagged as a discrepancy that isn't there.
  - **Feature sets, declared per dataset in the preregistration (decision #21):**
    - **Primary:** the largest available `exogenous` set. It drives the gate.
    - **Secondary:** the primary set plus `lagged_measured` features. It is reported with its `approximate` label and never drives the gate on its own.
    - If a dataset has no exogenous features (for example, pure teleoperation with no logged setpoints), the primary set is `lagged_measured`, and its result is `approximate`.
  - **The prediction model, refit in full every time:**
    - **Primary:** ridge regression on a fixed, preregistered basis expansion of the features: cubic B-splines per feature, plus products of the command features with the state features. The penalty is fixed in the preregistration, never tuned on these data.
    - **Cross-validation by recording session** (leave-one-session-out). Segments of one recording never straddle folds, because neighbouring segments share conditions and would inflate R².
    - **Why ridge is primary:** it has a closed-form leave-one-session-out solution, which makes full refits for every permutation affordable.
    - **Secondary:** gradient-boosted trees, reported as exploratory.
  - **Effect size per channel c:** the out-of-sample R²_c.
  - **Null hypothesis per channel:** H₀,c: the standardized innovation series of channel c is independent of the feature series.
  - **The randomization test (A-045 corrects A-038):**
    - **The complete transformation group.** For a segment with n_s standardized innovations, the cyclic rotations {0, 1, …, n_s − 1}, **including the identity and the small shifts**. Within a fold, the group is the product over **sessions**, which are independent by design, and over the segments inside each session, which needs the joint condition below (A-058).
      - Each permutation draws, independently for every segment, a rotation **uniformly over the whole group**.
      - The same rotation applies to every channel of a segment, and the features never move.
      - No rotation crosses a gap, reset or recording boundary.
    - **What v7.1 got wrong:** it drew offsets only from [τ_dec, L − τ_dec]. That excluded the identity and the small shifts, so the draws didn't come from a group, and (b + 1)/(B + 1) had no exact guarantee. The exclusion isn't needed now: the tested series is approximately white, so even a one-sample shift decorrelates it.
    - **Assumption A_CI** (stated in the preregistration, diagnosed, never claimed as proven): under H₀,c, within each segment, the standardized innovation vectors are exchangeable in time and independent of the feature series. For i.i.d. innovations and `exogenous` features it holds, and then (X, rotₖ(U)) has the same distribution as (X, U) for every rotation k in the group.
    - **Joint invariance across a session's segments (A-058).** Rotating several segments of one recording independently is exact only if they are **jointly** invariant. Being exchangeable one at a time isn't enough: segments of one session could share a dependence that independent rotations would destroy. The condition, and how it is met:
      - **Condition A_CI-joint:** conditional on session-level constants Z (a fixed sensor offset, a temperature level, the environment), the standardized innovations of all of a session's segments are mutually independent and i.i.d. in time, and independent of the features.
      - **Shared constants are harmless.** A constant offset shared by all segments doesn't change under rotation: each segment keeps the same set of values. Only **time-varying** shared effects break the condition, and those show up as drift within segments (diagnostic 5).
      - **VAR branch: cross-segment independence follows from the model,** under a correct VAR(p) with independent driving noise. The first p samples of each segment are lags only, so every tested innovation is computed from p samples inside its own segment. By the VAR's own structure, that is the true innovation: independent of everything earlier, including the previous segment, however short the gap.
        - **But the data can't confirm it (A-066).** A session has few gaps, so a test at the junctions has little power: with 30 junctions, even a perfect result can only rule out correlations above about 0.3. And uncorrelated isn't the same as independent. So a multi-segment session is labelled `approximate` in **both** branches.
      - **State-space branch: only approximately.** Each segment restarts from the stationary prior, but the true noise state carries over a short gap, so a segment's first innovations still depend on the previous segment. A guard band of H_ss (the time for the noise state's slowest mode to decay to 1%) is dropped after every gap shorter than H_ss, and the result is labelled `approximate`, like every multi-segment session.
      - **The exact route (A-066):** test **one segment per session**, the longest, chosen by length alone before any residual is computed. That needs no joint condition, and it is the only route to `exact_under_A_CI`. The multi-segment analysis is run as well and labelled `approximate`.
    - **Why stationarity alone isn't enough.** A stationary but autocorrelated series is not circularly invariant: rotating it joins its last sample to its first and creates a jump that never happened in the experiment. That was the problem with rotating v7.1's raw residuals. It disappears for standardized innovations, to the extent the noise model is right.
    - **p-value:** p_c = (b_c + 1)/(B + 1), with rotations drawn uniformly from the complete group, with replacement. Under A_CI this is valid, P(p_c ≤ a) ≤ a for every a, and slightly conservative (Phipson and Smyth, 2010).
    - **Sequential stopping (Besag–Clifford, A-050):**
      - In each fold, permutations for channel c stop once h = 10 exceedances (a permuted R²_c at least as large as the observed one) have been seen; then p_{k,c} = h/ℓ, where ℓ is the number of permutations drawn.
      - If B_max = 2,000 is reached first (A-051), p_{k,c} = (b_{k,c} + 1)/(B_max + 1).
      - This p-value is also valid. Under an exact null it needs about **62** permutations on average instead of 2,000 (Appendix A). Channels with small p-values still run to 2,000, which is where precision matters. That expectation is **not** assumed where A_CI holds only approximately (A-057).
      - The same rule is used in the real analysis and in P-2.12.
  - **Two kinds of diagnostic, never confused (A-066).** v8.1 let a channel keep the exact label because a test was "not significant at 0.01". But a weak test misses real problems: with 300 samples, a feature-dependent variance with a 20% spread would have passed unnoticed about 93% of the time (Appendix A). So:
    - **A screen** can only take a label away. Passing one means nothing was found, not that nothing is there. Diagnostics 1–6 below are screens.
    - **An equivalence test** must *show* that a departure is smaller than a preregistered margin. Too little data means it fails, and the label drops to `approximate`. The exact label needs all three equivalence tests, E1–E3, after the screens.
  - **Screens for A_CI, per segment** (preregistered):
    1. **Boundaries:** the segment lies between gaps, resets or recording boundaries (Phase 1 report).
    2. **Length:** n_s ≥ 200 innovations and ≥ 60 s, after removing the model-simulation burn-in.
    3. **Whiteness:** a multivariate portmanteau (Hosking) test on the standardized innovations at lags 1–20, at preregistered level 0.01.
    4. **Variance homogeneity:** per channel, the two halves' variances agree within a preregistered ratio (default [0.8, 1.25]).
       - **And no dependence of the variance on the features (A-058):** a regression of the squared standardized innovations on the features, within the fold, is not significant at 0.01 (a screen; the evidence comes from E3). Exchangeability needs more than an unpredictable mean: if the noise got louder in some maneuvers, rotating it would mix those periods up.
    5. **Mean stationarity:** per channel, the two halves' means agree within preregistered tolerances.
    6. **Segment junctions (A-058):** across all gaps in a session, the last innovations before a gap are uncorrelated with the first ones after it (pooled test at 0.01), and the segments' variances agree within the ratio of (4). This can only expose a problem; it never supports the exact label.
  - **Equivalence tests, per channel, over all its tested innovations (A-066),** each at level 0.05:
    - **E1, no memory in the values:** every autocorrelation at lags 1–20 is shown to be within ±0.1.
    - **E2, no memory in the size:** the same for the **squared** innovations. This catches bursts of noise, which are uncorrelated but not independent.
    - **E3, no feature-dependent variance:** the squared innovations are regressed on the features, plus time within the segment. The effect is c_h, the spread (standard deviation over mean) of the variance the regression predicts. The upper 95% bound on c_h must be **≤ 0.25**.
    - **All must pass, so no multiplicity correction is needed:** the chance of wrongly passing a channel with any one departure at its margin is at most 0.05.
    - **Data needed:** about 2,500 innovations per channel for E1 and E2 together to pass with probability 0.97 when nothing is wrong; at 2,000 it is 0.83. E3 needs fewer (Appendix A). Shorter data can't earn the exact label.
    - **The margins come from their consequences, not from taste.** P-2.15 puts the departures exactly at their margins and measures the test's false-flag rate there. If the rate isn't acceptable, the margins are tightened before the preregistration is frozen.
    - **What passing means:** the departures we know how to measure are small enough not to matter. Independence itself can't be proven from finite data, and higher-order dependence stays an assumption. The bundle says so.
  - **Validity label, per channel:**
    - **`exact_under_A_CI`:** the primary features are all `exogenous`, **one segment per session** is used, every segment used passes screens 1–5, and the channel passes equivalence tests E1–E3 (A-066). The name states a condition: the test is exact **if** A_CI holds. It never says A_CI was verified.
    - **`approximate`:** the features include `lagged_measured` ones, or a segment fails whiteness (3) or variance homogeneity (4), or a session contributes several segments, or an equivalence test E1–E3 doesn't pass, but the segments have n_s ≥ L_min = max(20·τ_dec, 60 s), with τ_dec the standardized innovations' decorrelation time (the first lag at which every channel's |ACF| is below 0.1).
      - The cyclic test is then only asymptotically valid. The join and any feedback dependence distort the null roughly in proportion to the fraction of samples within τ_dec of the join or within the feedback horizon.
      - Its actual error rate is measured by P-2.12, which must show it is acceptable (A-053), not merely fail to show it is bad.
      - A model-based (sieve) bootstrap is **not** used as the fallback, because its validity rests on the same noise model whose failure triggered the fallback.
    - **`not_assessed`:** the segments that remain cover less than 50% of the channel's proper-training data, or come from fewer than 2 sessions.
    - A segment that fails mean stationarity (5) is excluded from the test and recorded as `residual_nonstationary`, with its operating conditions. Non-stationary residuals are a symptom (sensor drift, or discrepancy that changes with conditions), so they are reported, never silently dropped.
  - **One multiplicity family for both checks (A-045 corrects v7.1).**
    - v7.1 applied Holm separately to the discrepancy test and the noise-floor test, each at 0.05. Both raise the same flag, so the false-flag rate of "any `model_discrepancy_suspected`" could approach 0.10. P-2.12's criterion of 0.05 would then have been failing by design.
    - Now **one Holm family** covers all 2·m hypotheses (m channels × the two checks, each merged over folds) at family-wise 0.05.
  - **Flag** `model_discrepancy_suspected` for channel c from this test only if **both** hold:
    - its Holm-adjusted p in the joint family < 0.05;
    - R²_c > R²* + ρ_c (R²* default 0.05; ρ_c below).
- **Noise-floor comparison:**
  - **The ratio:** R_c = (Var(ε̂_c) − E_c) / σ²_floor,c: the innovation variance that parameter error does **not** explain (E_c is its upper bound, defined below), over the measurement-noise floor, per channel. It is computed per fold and merged as above.
  - **Parameter uncertainty, computed at each operating point rather than assumed (A-054).** v7.2 said out-of-sample variance is inflated by about 1 + p_eff/m_data, so by at most 9%. That is an average, not a bound. At a high-leverage maneuver, or along a weakly identified direction, prediction variance can be far larger. Now:
    - **Fold-specific prediction covariance:** for each held-out time t in fold k, Σ_param,k(t) = J̄ₜ Cov₋ₖ J̄ₜᵀ.
      - J̄ₜ is the held-out Jacobian at that operating point, passed through the same temporal VAR filter as the innovations, with channels kept.
      - Cov₋ₖ is the fold model's parameter covariance: whitened Gauss–Newton with the prior, free coordinates only.
      - Because J̄ₜ is evaluated at each held-out operating point, leverage is accounted for.
    - **What has to be bounded: the error in this dataset, not its average (A-065).** The fitted model is one draw. The part of a channel's innovations caused by wrong parameters is
      e_c = mean over held-out times t of (ŷ_c(t; θ̂) − ŷ_c(t; θ_true))², with both predictions passed through the noise filter.
      - It contains **variance and bias together**, because it is the actual squared error.
      - Its *average* over repeated datasets is variance plus bias². v8.1 bounded that average, and the review asked for a separate upper bound on the bias. But even a perfect bound on the average doesn't bound e_c. In a simulated linear example, v8.1's bound covered the actual error in only 43–62% of datasets, depending on the prior (Appendix A). In the rest, parameter error could have been mistaken for missing physics.
      - So the target is now e_c itself, which bounds both parts in one step.
    - **The bootstrap bound, Q_boot,c,** run once per real analysis (T2, Cloud Batch):
      - B = 199 replicates. Each simulates data from θ̂ and the fitted noise model, on the same missions and missing-data pattern, and redoes the **complete** cross-fitting (all K fold fits, restarts included).
      - Replicate b gives e*_{b,c} = mean_t (ŷ*_{b,c}(t) − ŷ_c(t; θ̂))². Its average over b is exactly the bootstrap variance plus the bootstrap bias², so bias isn't estimated separately and then trusted.
      - **One bound for all channels at once (A-074).** v8.2 bounded each channel separately. Six separate 99% bounds can all hold together as rarely as 94% of the time, and the checks use all six. So the bound is now **simultaneous**:
        - Each replicate's errors are divided by a fixed scale per channel, s_c (the average error Gauss–Newton predicts, computed once from the fitted model), and the replicate's score is its **largest** scaled error: M_b = max_c e*_{b,c} / s_c.
        - q = the **198th smallest of the 199** values of M_b, and Q_boot,c = q · s_c for every channel.
        - The price is small when channels share parameters: about 10% larger bounds in a six-channel example (Appendix A prints it). It grows if channels depend on separate parameters, to at most about 1.5 times in the extreme case of one separate direction each.
      - **What the 99% means (A-075), as three separate statements that are never merged:**
        1. **Nominal, and conditional on the model:** *if* the real error and the bootstrap errors were exchangeable, which needs the fitted model, the noise model and the fitted parameters to stand in perfectly for the truth, the real error would fall below the bound with probability 198/200 = 0.99. They aren't exactly exchangeable: the bootstrap is generated from θ̂, not from the true parameters. **So 0.99 is a design level, not a guarantee.**
        2. **Demonstrated, in named synthetic cases:** P-2.14 measures how often the bound really holds. This is the only coverage figure Strathe quotes, always with its cases.
        3. **For a real vehicle: no coverage guarantee.** The true parameters are never known, so it can't be checked there. What is tested on a real vehicle is *prediction* on unseen sessions (Phase 5's conformal intervals), which doesn't rely on this bound.
      - B is fixed in advance and never extended after looking. The rank already allows for having only 199 replicates.
    - **The Gauss–Newton bound, Q_GN,c:** built the same simultaneous way, as the 99% quantile of the largest scaled error over 10,000 parameter errors drawn from N(0, Cov₋ₖ), propagated through J̄ₜ at each held-out operating point. It is cheap, so P-2.12 uses it.
    - **Bias from the prior needs its own term.** The prior pulls estimates toward its centre on purpose. A bootstrap started from the already-pulled estimate sees too little of that pull.
      - Q_prior,c = the largest mean-square prediction shift over all true parameters inside the prior's own 95% region. In the linearization, that is one largest-eigenvalue calculation, and it covers every channel at once.
      - **This is conditional on an assumption (A-073): the true parameters lie inside that region.** The prior is a judgement, so nothing guarantees it. The bundle states the condition wherever it states the bound.
      - **The region is wider than it sounds.** With 6 parameters, the joint 95% region reaches 3.55 prior standard deviations in a single direction; with 20, it reaches 5.6. So v8.2's simulation with the truth "three standard deviations away" was still **inside** the region, and tested nothing about a wrong prior.
      - **When the truth lies outside, two protections apply:**
        - **A prior-conflict check.** The parameters the data alone suggest are compared with the prior: d² = (θ̂_data − θ₀)ᵀ(Σ_prior + Cov_data)⁻¹(θ̂_data − θ₀), over the identifiable directions, against a χ² distribution. If p < 0.01, the fit is marked `prior_conflict`. Every channel the conflicting directions influence is `NOT_ASSESSED` until the prior is corrected by a documented amendment, using evidence other than the held-out data.
        - **A sensitivity report.** E_c is also computed with the 99.9% region. If that changes any channel's verdict, the bundle says the result depends on the prior.
      - **What the check can't see:** a wrong prior in a direction the data say little about. No data-based check can find that. 2d's influence analysis covers it: if such a direction matters to a prediction, the channel is already `NOT_ASSESSED`.
      - **In simulation** (six parameters, linear model), with the truth 5 prior standard deviations out, the full bound still held in every dataset, while the bootstrap part alone fell to 82–96%. At 10 standard deviations with a very tight prior, the full bound held 93% of the time, and 98% of datasets were either covered or flagged. A nonlinear model may do worse, which is why P-2.14 tests it.
    - **Combined, without assuming anything about how they interact:** E_c = (√max(Q_GN,c, Q_boot,c) + √Q_prior,c)². The size of a sum of two errors is at most the sum of their sizes (the triangle inequality), so this holds even if they line up perfectly.
    - **ρ_c = E_c / Var(ε̂_c),** used in the discrepancy flag. Using the larger bound can only make false flags rarer than in P-2.12, which uses Q_GN and Q_prior.
    - **Where no bootstrap can help,** i.e. at active bounds and in weak or unidentified directions, 2d's influence analysis decides. If such a direction moves channel c's predictions by more than I*, that channel's check is `NOT_ASSESSED`: these data can't tell a wrong parameter from missing physics.
    - **Over the operating scope, not only on average (A-065).** E_c is also computed per operating cell, as a second simultaneous bound: the largest scaled error over **every channel and cell** together (A-074). A cell where it exceeds 2·ρ_max of the innovation variance is left out of what a `PASS` covers, and the bundle lists it. A good average can't hide one badly known maneuver.
    - **A cap on ρ_c (A-059).** If ρ_c > ρ_max (default 0.05, decision #16), the channel is `NOT_ASSESSED`: parameter error alone could explain too much of it to blame anything on missing physics.
      - **The price of the stricter bound:** it is typically 2–3 times the average error, so more channels may need more data before they can be assessed. As a guide, with 10 effective parameters and 2,500 effective samples, ρ_c is about 0.01 before the prior term, well inside the cap.
      - P-2.12 measures power at the hardest allowed threshold, R²* + ρ_max, so its power result covers every channel that is assessed.
    - **What the bundle may say:** the bundle has four fields, and every report prints all four together (A-075):
      - `nominal_level: 0.99 (conditional on the bootstrap model)`
      - `demonstrated_coverage: every P-2.14 case passed its test of at least 0.95, all channels at once, at 95% confidence per case`, with the cases named. Quoted together, the cases show 0.946 at 98.75% confidence each, and the field says so (A-086)
      - `conditions: true parameters inside the prior's 95% region; no active bounds; no prior_conflict`
      - `real_vehicle_guarantee: none`

      A small synthetic vehicle can't show coverage for every nonlinear model or operating envelope, so the claim always names the cases.
    - **No fixed inflation factor is applied anywhere.**
  - **The floor is estimated independently of the dynamics fit, from a recorded source (A-039):**
    - **What the floor is meant to contain (A-054):** sensor measurement noise, plus vibration above the model's bandwidth f_v (thruster-induced vibration a rigid-body model isn't meant to explain), declared as such. It must **not** contain real rigid-body motion below f_v, such as station-keeping movement and control-induced fluctuations during a hover. v7.2's plain hover source contained both, which makes the floor too large and hides discrepancies.
    - **`reference_hover`** (preferred): hover with the thrusters running, with an **independent motion reference** logged at the same time (for example an external motion-capture system, or a higher-grade sensor).
      - Noise = sensor − reference, time-aligned as in Phase 1. σ²_floor = Var(sensor − reference) − σ²_ref, with σ²_ref from the reference's own calibration.
      - Required: σ²_ref ≤ 0.1·σ²_floor, so the correction stays small.
    - **`redundant_hover`:** several sensors of the same quantity, in which the true motion cancels.
      - **At least four sensors (A-059).** With three, the three-cornered hat (σ²_a = ½[Var(a − b) + Var(a − c) − Var(b − c)]) has exactly as many equations as unknowns, so nothing can check it. v8 said it would reject correlated sensors; it wouldn't. Correlated noise can give three **positive but wrong** variances (Appendix A).
      - Four sensors give six pairwise differences for four variances. The two spare equations test for **uneven** correlation, at a preregistered level of 0.05. A significant misfit rejects the source.
      - **What no difference method can see:** noise correlated equally across all the sensors, such as a shared supply or temperature effect. It cancels in every difference, so the estimates fit perfectly and come out too small, however many sensors there are (Appendix A). So a pass is never described as proof of independence. The floor is raised to allow for a shared correlation of up to 0.1 (divided by 1 − 0.1, preregistered), and only `reference_hover` measures the shared part.
      - The sensors must also be **physically independent by design:** separate units, power, mounting and electronics, documented.
      - **Three sensors only:** allowed as `redundant_hover_assumed`, only with the documented physical-independence argument. The floor is then the **largest** value consistent with correlations up to |r| = 0.3 (preregistered), and the bundle says independence was assumed, not tested.
      - Vibration of the shared frame is common to all sensors, so it cancels too. The vibration part of the floor therefore comes from the spectral estimate, never from this method.
    - **`spectral_hover`:** no reference available.
      - From the hover spectrum above f_v, where rigid-body motion contributes < 1% of the measured power, only the **high-frequency** noise level is taken.
      - **A flat spectrum above f_v doesn't show the noise is white below it (A-059).** Bias instability and random walk are low-frequency, and a hover can't separate them from real motion. So the low-frequency part comes from an **Allan variance** analysis of a long bench recording with the vehicle at rest (no motion to separate), or from the manufacturer's upper values.
      - The floor is the hover's high-frequency level plus the low-frequency terms integrated over the band. Bench and hover each supply the part they can measure without motion.
    - **`empirical_bench`:** the vehicle at rest with the thrusters off. This usually **understates** in-mission noise, which biases R_c **up**, and the bundle notes that.
    - **`spec`:** a manufacturer value, treated as known. The **upper** end of the spec's range is used, and the result is labelled.

    A noisy bench estimate is never treated as a known constant.
  - **Confidence bound by stationary block bootstrap** (Politis–Romano), with B = 2,000:
    - The innovations, and the floor samples (if empirical), are resampled **independently**, so the bound reflects uncertainty in **both** the numerator and the denominator.
    - Each has its own expected block length, chosen by the Politis–White rule applied to the **squared, centred** series. The precision of a variance estimate depends on the autocorrelation of the squared values, not of the values themselves.
    - Blocks never cross segments.
    - Each replicate gives R*_c = (Var*(ε̂_c) − E_c) / σ²*_floor,c. With a `spec` floor, only the numerator is resampled. E_c is the fixed upper bound from above.
  - **Test:**
    - H₀,c: R_c ≤ κ, with κ = 2 (preregistered).
    - Bootstrap p-value: p_c = (#{R*_c ≤ κ} + 1)/(B + 1).
    - Fold p-values are merged by 2·mean, as for the discrepancy test, then Holm in the **joint family** with it, at family-wise 0.05.
    - **Flag** `model_discrepancy_suspected` for channel c if its Holm-adjusted p in the joint family < 0.05.
  - A large fitted VAR order p is reported as a warning sign.
- **Consequence, the residual-adequacy gate (2e):**
  - **`PASS`:** assessed, with no flags, for every channel used by the declared outputs.
    - **A channel's result can contribute to `PASS` only if its validity label passed P-2.12 (A-053):** an upper bound on that label's false-flag rate within the maximum acceptable rate, and a lower bound on its power ≥ 0.80.
    - A label that could not establish both, because it failed or because too few datasets carried it, counts as `NOT_ASSESSED`. Not finding a problem is not the same as showing control.
    - This applies to `exact_under_A_CI` as well as to `approximate`.
    - **The bundle quotes the tolerance actually demonstrated (A-063),** for example "false-flag rate ≤ 0.070 at 95% confidence, in P-2.12's simulated scenarios". It never says "5% false-positive rate": 0.05 is the test's nominal level under its assumptions, not a measured result.
    - The validity label of every channel is recorded with the gate.
  - **`FLAGGED`:** any `model_discrepancy_suspected`.
  - **`NOT_ASSESSED`:** the validity conditions could not be met.
  - `FIT_ACCEPTED` requires `PASS`; `FLAGGED` or `NOT_ASSESSED` caps the fit at `FIT_CONDITIONAL`.
  - The flags, the features that predict the residual, its size, the excluded segments and any `residual_nonstationary` records are written to the bundle.
- **Error rates and power** are established by the Monte Carlo study P-2.12 (2e).

**P-2.11a, the VAR branch (T1, tested property, statistical):**
- On synthetic residuals from a known VAR with known Σ, the procedure recovers Aⱼ and Σ within tolerance.
- The whitened innovations pass a multivariate portmanteau test for whiteness, with covariance ≈ I.
- Segments are never bridged.
- The **same** filter and L_g are applied to residuals and Jacobian rows (checked by comparing r̃ with J̃·δθ for a small perturbation δθ).
- The m_data counted by the implementation equals the count defined in 2b on hand-built cases with masked rows, segment starts and excluded channels.

**P-2.11b, the state-space branch (T1, tested property, statistical):**
- **Recovery:**
  - On synthetic, **irregularly sampled** data from a known CAR process (with jitter, dropouts and gaps), the procedure recovers F, Q_c and R within tolerance.
  - The innovation covariances Sₖ match their known values.
- **Δt dependence:** for the same continuous process, Φ and Q computed at each Δtₖ agree with a fine-step reference simulation. A fixed-Δt discretization applied to jittered data fails this test (checking that the test can detect the error).
- **Whiteness:** the standardized innovation sequence (by index) passes a multivariate portmanteau test, with covariance ≈ I.
- **No propagation across gaps:** perturbing data in one segment leaves every innovation in the next segment bitwise unchanged.
- **Shared transform:** r̃(θ + δθ) − r̃(θ) ≈ J̃·δθ for small δθ, within the linearization error.
- **m_data accounting:** hand-built cases with missing scalars, fully missing times, excluded channels and segment restarts.

**Identifiability.**
- **SVD of the scaled, whitened Jacobian** A = J̃ D_θ (free parameters only); F = AᵀA is never formed.
  - Weak directions: sₖ/s_max < τ_s.
  - **Unidentified directions:** sₖ/s_max < τ_0 (data curvature effectively zero).
  - Each is reported as a combination with loadings, plus each parameter's weak-direction loading ‖P_weak eᵢ‖.
- **Prior influence, with a defined denominator:** r(v) = vᵀH_prior v / max(vᵀAᵀAv, ε_data).
  - If vᵀAᵀAv < ε_data, the direction is labelled **`unidentified_by_data`** (the ratio isn't reported as a number).
  - If r(v) > r_max, it is **`prior_dominated`**.
- Effective sample size is a diagnostic only; the whitening is validated by P-2.11a/b and the 2d coverage study.
- `bound_limited`: at a bound with an outward KKT multiplier.
- Profile likelihood: Δχ² = 3.84 is a method under regular asymptotics, which 2d confirms or rejects.
- **Final identifiability acceptance** (fit gate) uses the influence analysis of 2d. It fails if any weak or unidentified direction is **prediction-critical** for the intended scope.

**Restart stability, preregistered thresholds:**

| Space | Agreement rule (defaults; final values fixed in the Phase 2 preregistration) |
|---|---|
| Identifiable directions | Projections agree within 2 standard errors (from the whitened Gauss–Newton covariance) |
| Prediction space | RMS difference of predicted outputs on proper-training windows ≤ 10% of the per-channel innovation σ |
| Cost | Cost-equivalence tolerance \|Δ(2f)\| ≤ 1, i.e. \|Δf̃_opt\| ≤ 1/m_data (2b) |

Spread along weak or unidentified directions is reported but doesn't fail the gate, unless the direction is prediction-critical.

### 2d. Uncertainty: influence first, then verify what matters (sets `uncertainty.method`)

**Declared outputs.** The bundle declares the customer-relevant predicted outputs yⱼ, for example per-axis body velocity at two horizons, and an **output scale** s_yⱼ for each, equal to that output's engineering threshold from Phase 5 (decision #4). The **envelope samples** are proper-training windows, balanced across the declared envelope (5e).

**Two influence measures:**
- **Scale influence of parameter i:**
  - Sᵢⱼ(x) = (∂yⱼ/∂θᵢ)·(s_θᵢ / s_yⱼ), with s_θᵢ the 2b scale.
  - Aggregated as the RMS over envelope samples, S̄ᵢⱼ.
  - Iᵢ = maxⱼ S̄ᵢⱼ: how far a scale-sized change in θᵢ moves an output, as a fraction of its threshold.
- **Uncertainty influence of direction v:**
  - Uᵥ = maxⱼ RMSₓ [ \|(∂yⱼ/∂z)·v\| · σᵥ / s_yⱼ ], with σᵥ the posterior standard deviation along v.
  - How far the *actual remaining uncertainty* in v moves an output, as a fraction of its threshold.

**Classification** (thresholds preregistered; defaults I* = 0.1, U* = 0.25):

| | Identifiable | Weak or unidentified |
|---|---|---|
| **Influential** (Iᵢ ≥ I* or Uᵥ ≥ U*) | T2: intervals reported, coverage verified | **Prediction-critical:** fails the identifiability gate for this scope. Remedy: more excitation data, a spec value, or a narrower scope. Never silently accepted |
| **Not influential** | Reported; no coverage study | Fixed or out of scope; T3 at most |
| Fixed by spec | None | None |

A numerically uncertain parameter that doesn't move the declared outputs is not a failure. A poorly identified direction that moves surge or yaw predictions is.

**Predictive uncertainty is the primary T2 target:** calibrated intervals on the declared outputs over the envelope and horizons.

| ID | Claim | Kind / tier | Scope |
|---|---|---|---|
| P-2.4 | Noiseless data from θ* → identifiable directions recovered to tolerance | Tested property, T1 | Inverse crime: estimator under its own assumptions only |
| P-2.5 | Bias of estimates and identifiable directions | Statistical (synthetic), T2 | Cramér–Rao is a diagnostic only |
| P-2.6 | Coverage of the T2 family, procedure below | Statistical (synthetic), T2 | Marginal and simultaneous reported |
| P-2.9 | Mismatch robustness: data generated differently from the fitting model (fine-step RK4, other noise, actuator lag, disturbances, θ* outside bounds, other rates) | Statistical (synthetic), T2 | Robustness, not real-world accuracy |

**P-2.6 procedure.**
- **The T2 family** = predictive-interval coverage for the declared outputs, plus intervals for influential identifiable parameters that the bundle reports.
- **Frozen before any synthetic fit runs:** the list of claims and the strata are committed with a hash in the preregistration (decision #3). An output that proves hard can **never** be dropped afterwards. A stratum the study fails to populate is reported as a failure of that claim, not removed.
- **Strata:** location (near bounds / interior) × excitation (rich / poor) × noise (low / high), up to **8 strata**. A stratum may be dropped *before* the study if the declared envelope can't reach it (for example, noise fixed at the measured level), and the reason is recorded.
- **Per claim and stratum:** empirical coverage; its exact one-sided 95% Clopper–Pearson lower bound; the width distribution. The interval score is reported as a **diagnostic**.
- **Acceptance per claim (preregistered):** lower bound ≥ p_min (0.90 for nominal 0.95) **and** mean relative width ≤ w_max.
- **`uncertainty.method = VALIDATED` only if every claim in the family passes simultaneously.** Requiring every claim to pass already holds the chance of wrongly validating to 5%, with no correction (an intersection-union test, as in 2c). Holm is used only when claims are **quoted side by side** (A-086). Otherwise it is `EXPLORATORY`, listing the failing claims. A partial pass never validates a subset after the fact; any sub-family must be declared beforehand.

**Sample size: sustained values.** Exact binomial power jumps up and down as N grows. The plan uses the **smallest N from which power stays ≥ 0.80 at every larger N**, checked up to **N = 5,000**; the values are identical to a check up to 1,500.
- **Assumptions:** true coverage 0.95, p_min 0.90, one-sided exact Clopper–Pearson at α = 0.05 per claim.
- **Sized for the whole family (A-086).** v8 sized N so that **each** claim passes with probability 0.80. But VALIDATED needs **all** of them. At N = 515 with 96 claims, each passes with probability 0.83, so a correct method would pass the whole family at most 23% of the time, even if the claims within each stratum moved together. N is now chosen so that **all claims pass together with probability 0.80**, treating them as independent, which overstates the N needed:

  | Family | Claims M_family | **N per stratum (A-086)** | Synthetic fits | Was |
  |---|---|---|---|---|
  | 6 axes × 2 horizons × 8 strata | 96 | **560** | **4,480** | 515 / 4,120 |
  | 6 axes × 2 horizons × 4 strata | 48 | **504** | **2,016** | 474 / 1,896 |
  | 3 in-scope axes × 2 horizons × 4 strata | 24 | **459** | **1,836** | 422 / 1,688 |

  With a Bonferroni correction as well, 96 claims would need 1,039. That is the cost of the old design, and it buys nothing here. The Bonferroni table below is kept for quoting claims side by side.
- **Script:** Appendix A.

| Family size M_family | First N reaching 80% | **Sustained N (use this)** |
|---|---|---|
| 1 | 179 | **203** |
| 10 | 340 | **365** |
| 24 | 396 | **422** |
| 48 | 449 | **474** |
| 50 | 450 | **475** |
| 96 | 489 | **515** |
| 100 | 503 | **528** |
| 400 | 596 | **621** |

**Cost is driven by strata more than by family size**, because N grows only slowly with M_family:

| Family | Claims M_family | N per stratum | Synthetic fits |
|---|---|---|---|
| 6 axes × 2 horizons × 8 strata | 96 | 515 | **4,120** (4,224 at the M_family = 100 planning value) |
| 6 axes × 2 horizons × 4 strata | 48 | 474 | **1,896** |
| 3 in-scope axes × 2 horizons × 4 strata | 24 | 422 | **1,688** |

- The resource gate times one synthetic fit, and the family is chosen to fit its budget (decision #3) **before** the study runs.
- Bonferroni figures are conservative planning values. The final **Holm family-wise power is simulated** with the real joint dependence between coverage outcomes before the study is frozen.
- The full 400-claim parameter study is T3.

### 2e. Fit status (T1 gates only)
Gates: first-order stationarity, curvature on the selected restart, restart stability, identifiability for the intended scope (including no prediction-critical weak direction), **residual adequacy (`PASS` required, 2c)**, bounds, physical plausibility, data integrity (Phase 1 and 2a). **Uncertainty is not a fit gate**: it sets the `uncertainty` record (2d, 5e). `fit_status` is the minimum over the gates.

| ID | Claim | Kind |
|---|---|---|
| P-2.1 | The exported restart is first-order stationary at its tolerance and not `negative_curvature`; an `inconclusive` curvature caps the status at `FIT_CONDITIONAL` | Tested property (by construction), T1 |
| P-2.2 | Export follows the selection rule. Cases: the audit's (a), (b) and (c); the cheapest restart with a confirmed witness; and the cheapest restart with a **false** Hessian witness that step 5 rejects | Tested property, T1 |
| P-2.7 | Failing any gate never raises `fit_status` | Tested property, T1 |
| P-2.8 | `run_full_pipeline.py` never exceeds `FIT_CANDIDATE` | Tested property, T1 |
| P-2.10 | Normalization equivalence, as stated in 2b: (a) f′ = c·f with s_f′ = c·s_f, (b) parameter units with matched scales, (c) one code path | Tested property, T1 |
| P-2.11a | VAR branch: recovery, whiteness, one shared whitening operator, segments, m_data count (2c) | Tested property (statistical), T1 |
| P-2.11b | State-space branch for irregular sampling: recovery, Δt-dependent discretization, whiteness, no propagation across gaps, shared Jacobian transform, m_data count (2c) | Tested property (statistical), T1 |
| P-2.12 | **The discrepancy and noise-floor checks, as actually used: error rates and power by an outer Monte Carlo study (A-038, A-045, A-050, A-051, A-053, A-057; a Cloud Batch T2 job).** Every dataset runs the **complete** procedure: K = 5 cross-fitted calibrations, the noise model, the parameter-error bound (Q_GN and Q_prior), the screens and equivalence tests, fold-by-fold tests with the 2·mean merge, both checks in one Holm family, and Besag–Clifford permutations (B_max = 2,000). Data are at the planned size, with a nonstationary mission and a **closed-loop** controller (PID on depth and heading) driven by setpoints. **Scenarios:** (S1) *complete null*, correct dynamics, with noise from a finite-order VAR in half the datasets (A_CI holds) and from a VARMA(1,1) in the other half (it holds only approximately); (S2) *partial null*, an omitted actuator lag in half the channels; (S3) *drift*, a slow drift added to one channel; (S4, reported only, not a gate) S1 data plus a **forbidden** contemporaneous measured velocity, to measure the errors-in-variables artefact that admissibility prevents. **Counts:** S1 3,000; S2 3,000; S3 300; S4 100. The secondary feature set runs on the first 1,000 datasets of S1 and of S2 (by seed index), reported only. **(1) The procedure overall, S1 and S2 separately:** the family-wise false-flag rate counts flags on true-null channels only, estimated as (datasets with ≥ 1 such flag)/N. **Pass** if its one-sided 95% Clopper–Pearson upper bound is ≤ 0.065. At N = 3,000 that passes with probability 0.968 at a true 0.05, and < 0.001 at 0.08. **(2) Each validity label ℓ, an acceptance rule, not a search for problems (A-053):** N_ℓ = datasets in which at least one true-null channel carries label ℓ; FWER_ℓ = the fraction of them with a false flag on a true-null channel labelled ℓ. **Pass** only if the 95% upper bound on FWER_ℓ is ≤ U(N_ℓ), the maximum acceptable rate for that size from the preregistered table (0.065 for N_ℓ ≥ 3,000, 0.070 for ≥ 1,500, 0.075 for ≥ 1,000), **and** the 95% lower bound on label-ℓ power (S2 datasets whose affected channels all carry ℓ) is ≥ 0.80. With N_ℓ < 1,000 the label can't pass. v7.2's rule (a lower bound above 0.05 blocks the label) only caught a clearly bad label; a label with a 12% rate and too few datasets would have slipped through. The design gives each label about 1,500 datasets: the VAR half uses one segment per session and at least 2,500 innovations per channel, so it mostly yields `exact_under_A_CI`; the VARMA half uses several segments per session and is `approximate` (A-066). The pilot counts the labels, and the design is adjusted before the study if either would fall short. At N_ℓ = 1,500 a true 0.05 passes with probability 0.942. **(3) Power, from the same 3,000 S2 datasets:** detection = every lag-affected channel flagged. **Pass** if the 95% lower bound is ≥ 0.80; at N = 3,000 that passes with probability 1.00 at true power 0.85, 0.868 at 0.82 and 0.047 at 0.80. **(4) Routing (S3):** success = the drifting channel is not `PASS`. **Pass** if the 95% lower bound is ≥ 0.90; with 300 datasets that passes with probability 0.951 at a true 0.95, and 0.046 at 0.90. **What a pass means (A-063):** 0.05 is the **nominal** level, which holds in theory when the assumptions hold exactly. The limits 0.065, 0.070 and 0.075 are **acceptance tolerances** for checking the implementation with a finite number of simulated datasets. A pass at 0.070 shows, at 95% confidence, that the rate is at most 0.070 in these simulated scenarios; it does not show 5%. Reports and bundles quote the tolerance, the sample size and the scenarios. **Power is measured at the hardest allowed effect-size threshold, R²* + ρ_max (A-059).** **Workload, pilot and fallback sizes:** below | Tested property (statistical), T2 |
| P-2.13 | **Feature admissibility and dependence horizons (A-045, A-051).** (a) The checker refuses a feature with no class, any contemporaneous measured feature, any `lagged_measured` feature that violates s < min D(t) − τ_η, any model-simulated feature whose tested residuals violate min D(t) > s₀ + τ_η, any simulated controller started from logged internal state, and any logged command whose dependency M(f, s) can't be reconstructed or reaches into D(t) − τ_η, checked on hand-built cases with latency, an integrator and a post-processed (non-causal) log. (b) Finite memory: perturbing every measurement before s − H_est leaves the state estimate at s bitwise unchanged. (c) The independence argument is written in the ledger: under H₀ and noise assumptions N1–N3 (measurement noise independent of process noise and inputs; measurement noise independent beyond τ_η; process disturbance independent of the past), every admissible `lagged_measured` value is independent of the residual it is paired with, and every `exogenous` series is independent of the whole tested residual series. (d) Numerically, on 10⁶ samples simulated from the model itself with the real residual construction and closed loop: each admissible feature's population R² is ≤ 0.005, and a contemporaneous measured velocity's is clearly larger (showing the check can see the artefact) | Tested property (statistical), T1 |
| P-2.14 | **Parameter error and the noise floor (A-054, A-059, A-064, A-065, A-073 to A-075).** (a) **Coverage of the bound (A-064, A-065, A-073, A-074).** On a small synthetic vehicle model with known true parameters, the full procedure runs on **600** simulated datasets per case (A-086). **A dataset counts as covered only if the bound holds for every channel at once**; the per-cell bound is scored separately, and counts only if it holds for **every channel and cell at once**. Nominal coverage: 99%. **Minimum that must be demonstrated: 95%. Pass** if, in every case and for both bounds, the 95% lower confidence bound on that joint coverage is **≥ 0.95**, i.e. at least 580 of 600. Each test passes with probability 0.989 at a true 0.98 and > 0.999 at 0.99, but only 0.032 at a true 0.95. **All eight tests (4 cases × 2 bounds) must pass:** at a true 0.98 that happens with probability 0.92. With v8's 500 datasets it was 0.81 (A-086). **Cases:** (i) an interior nonlinear model; (ii) a high-leverage maneuver where 1 + p_eff/m_data understates the error; (iii) an informative prior with the truth two prior standard deviations from its centre; (iv) **a wrong prior,** with the truth at 1.5 times the radius of the prior's 95% region, so clearly outside it. In (iv) a dataset counts as safe if the bound holds **or** `prior_conflict` was raised, and the two rates are also reported apart. **What a pass claims:** every case has joint coverage of at least 95%. Requiring all of them to pass needs no multiplicity correction, because the chance of passing when any one is truly below 95% is at most 5%. **What it doesn't claim:** that the four quoted lower bounds are all correct at once. When they are quoted side by side they are recomputed at 98.75% confidence each (580 of 600 then shows 0.946, so 0.95 isn't claimed at that level). Per-channel coverage is reported too, labelled `marginal`. **If a case fails,** the bound is multiplied by a factor chosen on separate development seeds and re-tested on fresh ones, and the bundle states the factor. (b) **At a bound:** with a true parameter at its limit, the influenced channel is reported `NOT_ASSESSED`, not flagged as missing physics. (c) **Four-sensor floor:** the known variances are recovered when noises are independent. With correlated noise that still yields **positive** three-sensor estimates, the three-sensor formula is shown to be wrong, and the four-sensor test rejects with power ≥ 0.80 when one pair is correlated by at least 0.3, at the planned data length. With noise correlated equally across all four, the test is shown **not** to reject, and the raised floor covers the truth for shared correlations up to 0.1 when the sensors have similar noise levels. (d) **Colored low-frequency noise:** with white noise plus bias instability and random walk, `spectral_hover` with the Allan terms recovers the floor within tolerance, and the high-frequency level alone is shown to understate it. (e) `reference_hover` recovers a known noise level from simulated hover data with real station-keeping motion, which plain hover variance overstates | Tested property (statistical), T2 (a), T1 (rest) |
| P-2.15 | **The equivalence tests (A-066).** On simulated innovations at the planned size, without refitting vehicles: (a) with one departure exactly at its margin (autocorrelation 0.1, squared autocorrelation 0.1, or c_h = 0.25), that test wrongly passes in at most 5% of cases (95% upper bound ≤ 0.065 on 3,000 datasets); (b) with no departure, all three pass together with probability ≥ 0.80 (95% lower bound); (c) **with all three departures at their margins at once**, the rotation test's family-wise false-flag rate has a 95% upper bound ≤ 0.075 on 1,000 datasets. If (c) fails, the margins are tightened and the study repeated on fresh seeds before Phase 2's preregistration is frozen | Tested property (statistical), T2 |

**P-2.12 workload (A-050, A-057).** P-2.12 is the largest study in Phase 2. It is not assumed to fit the Google Cloud credit until the resource-gate pilot has measured it, and the table separates what is expected under an exact null from the conservative worst case.

| Item | Count | Note |
|---|---|---|
| Datasets | 6,400 | S1 3,000 + S2 3,000 + S3 300 + S4 100. Power reuses S2, so there is no separate set |
| Secondary-feature runs | 2,000 | The first 1,000 of S1 and of S2: full permutation tests of their own, reported only |
| Vehicle calibrations | **32,000** | 6,400 × K = 5 cross-fits. Usually the dominant cost. P-2.14(a) is separate: 4 cases × 600 datasets × 200 cross-fittings × 5 folds = 2.4 million fits of a **small** model, about 670 vCPU-hours (about $27) at an illustrative 1 second each (A-086) |
| Noise-model fits | 32,000 | One per fold |
| Ridge refits per dataset run, m = 6 channels, K = 5 folds | Exact null (S1 with VAR noise): ≈ 1,905. S2 with VAR noise: ≈ 30,970. **Worst case: 60,030** | Besag–Clifford: ≈ 63.5 per null channel per fold where A_CI holds exactly; up to 2,001 otherwise |
| Noise-floor bootstrap | 2,000 variance ratios per channel per fold per dataset | Negligible |

- **Expected versus worst case (A-057):**
  - The expectation of ≈ 62 permutations holds only under an **exact** null, where p-values are uniform. In VARMA datasets (A_CI approximate), p-values may run small, and those channels can approach 2,000. They are budgeted at the worst case, not at the expectation.
  - The secondary feature set gets its own full permutation tests, so its runs count separately.
  - **Planning case** (exact-null expectation only for VAR-noise null channels; worst case everywhere else, including VARMA, S3, S4 and every secondary run): ≈ **373 million** ridge refits.
  - **Worst case** (every dataset run at 60,030): ≈ **504 million**.
- **Why a refit is cheap:** the features never move in this test, only the residuals rotate. So the per-session matrices of the closed-form leave-one-session-out ridge are computed once per fold, and each permutation costs one product of size n·p.
- **Cost:** vCPU-hours ≈ 32,000·c_fit + 6,400·c_sim + (refits)·c_ridge, with each unit cost measured by the pilot.
  - **Illustration:** calibrations at c_fit = 3 vCPU-minutes take 1,600 vCPU-hours (about $64 at an illustrative on-demand $0.04 per vCPU-hour); at 30 vCPU-minutes, 16,000 vCPU-hours (about $640).
  - Ridge refits at an illustrative 10 ms each take about 1,040 vCPU-hours in the planning case (about $41) and 1,400 in the worst case (about $56).
  - So the study fits the trial allowance only if calibrations are cheap. The pilot decides, and the reservation uses the worst case.
  - The estimate uses on-demand prices; the tasks are retry-safe, so they can run on Spot.
- **Pilot (stage A):** datasets 0–99 of S1 and S2, by seed index. They are part of the confirmatory sequence, not extra. The pilot measures each c. It may stop the study only for cost, or for futility (a 95% lower bound on false flags already above 0.05). Neither can produce a pass.
- **Size, chosen from cost alone** before any further result is seen, from this preregistered table (Appendix A). The report states which size was run.

| N per null scenario (S1, S2) | False flags: pass if upper bound ≤ | P(pass) at true 0.05 / 0.08 | Power (same S2): P(pass) at 0.85 / 0.80 |
|---|---|---|---|
| 3,000 | 0.065 | 0.968 / < 0.001 | 1.000 / 0.047 |
| 1,500 | 0.070 | 0.942 / 0.001 | 1.000 / 0.049 |
| 1,000 | 0.075 | 0.949 / 0.013 | 0.993 / 0.043 |

- **Below 1,000** P-2.12 is not run. The residual-adequacy gate then can't be `PASS`, so fits stay at `FIT_CONDITIONAL` at best. That consequence is stated, never worked around.
- **The $300 Free Trial credit is one-time and valid for 90 days (A-056),** not monthly. P-2.12 must fit inside the trial-lifetime allowance together with everything else, and finish before the trial ends. The trial also has its own limits, including on concurrent vCPUs; check the current terms before sizing.

**Exit gate:** T1 claims pass; re-scoring armfix gives a `fit_status` with reasons; T2 studies are scheduled behind the resource gate. Completion test: an independent engineer can ingest a reference recording and get an honest calibration assessment.

---

## Phase 3: Physics correctness (F-05, F-07 · STR-008)

Two kinds of claim, never mixed:
- **(A) Theorems** about the autonomous passive equations.
- **(B) Tested properties** of the actual implementation.

The energy and passivity theorems don't apply to the teacher-forced workflow.

| ID | Claim | Scope | Kind / independence |
|---|---|---|---|
| P-3.1 | M = Mᵀ ≻ 0 | Feasible region of accepted parameters (joint constraints or Cholesky-style parametrization) | Theorem + tested property |
| P-3.2 | νᵀC(ν)ν = 0 | Full coupled M, with C built from M | Theorem |
| P-3.3 | **Implemented damping is dissipative** (`dynamics_model.py:715`, element-wise on the relative velocity): F_damp(ν_r) = L ⊙ ν_r + Q ⊙ \|ν_r\| ⊙ ν_r. With Lᵢ, Qᵢ ≤ 0 (bounds such as X_u ∈ [−50, −1]): ν_rᵀF_damp = Σ Lᵢν_{r,i}² + Σ Qᵢ\|ν_{r,i}\|³ ≤ 0; equivalently F_damp = −D(ν_r)ν_r with D = diag(−Lᵢ − Qᵢ\|ν_{r,i}\|) ⪰ 0 | Passive damping only; lift, actuator and loaded terms excluded | Theorem + tested property: ± velocities, zero, each DOF alone, mixed axes, parameters at bounds, nonzero current, and the force actually returned by `compute_acceleration()` |
| P-3.4 | dE/dt ≤ 0, E = ½νᵀMν + U(η) | Autonomous, unforced, no current, no extra terms, attitude self-integrated | Theorem + tested property |
| P-3.5 | **Current, frame-explicit:** with world current v_c^n (constant, uniform, irrotational), the body-frame current is v_c^b = R_nbᵀ v_c^n, using the vehicle's current attitude R_nb (body→world); the angular current is zero; ν_r = ν − [v_c^b; 0]. Damping depends only on ν_r and is zero when ν = [v_c^b; 0]. The transport term from a rotating body frame (`_relative_to_water`) is included and tested. | Declared current model | Theorem + tested property, with frame mapping tested on named basis vectors |
| P-3.6 | **Restoring, scoped to what is actually established (A-021).** (i) *Hydrostatic theorem:* at the declared upright equilibrium, ∇²_{φ,θ}U ≻ 0 gives a **strict local minimum of U in roll and pitch only**. Under **exact** neutral buoyancy (**W = B**, a mathematical condition of the theorem) U does not depend on x, y, z or yaw ψ, so the full-pose equilibrium is **not isolated**: it is a continuum of positions and headings. (ii) *Reduced-attitude stability:* restoring moments and the tilt kinematics depend only on ν and the tilt (the gravity direction in the body frame, R_nbᵀe_z ∈ S², which avoids Euler singularities). So (ν, tilt) is a closed autonomous subsystem when there is no current and no position-dependent force. With M ≻ 0 (P-3.1) and dissipative damping (P-3.3), E = ½νᵀMν + U(tilt) is locally positive definite about (0, upright), so this **reduced system is Lyapunov-stable**. (iii) *Asymptotic, reduced system only:* with strictly dissipative damping on every velocity component (all Lᵢ < 0), Ė = 0 forces ν = 0. Then ν̇ = 0 forces zero restoring moment, so by LaSalle the tilt returns to upright within the neighbourhood where the minimum is strict. (iv) *Not claimed:* stability of position or heading. A neutrally buoyant vehicle with no positional restoring term can stop anywhere, and damping does not return it. A full-pose claim requires a declared restoring mechanism (tether, mooring or controller) whose potential is positive definite over every non-neutral coordinate, with remaining symmetries stated. **(v) Exact versus approximate neutrality (A-032):** the theorem needs W = B exactly. A physical vehicle measured within a tolerance \|W − B\| ≤ ε_WB is classified `approximately_neutral`, a label about the vehicle, not a condition of the theorem. For any W ≠ B the theorem does not apply: there is a net vertical force, the vehicle has no rest equilibrium, and it settles toward a steady heave velocity. The bundle records the measured imbalance, and any stability statement about a real vehicle names it. | Autonomous passive model, declared hydrostatics, W = B exactly | Theorem (SymPy for (i); written Lyapunov/LaSalle argument for (ii) and (iii)) + tested property (with W = B set exactly: a tilted vehicle returns upright while its horizontal position stays displaced; with W ≠ B: the test asserts a nonzero steady heave velocity, confirming the theorem's precondition matters) |
| P-3.7 | RᵀR = I, det R = 1; **internally, orientation is rotation matrices or quaternions**; Euler angles only at declared interfaces with a stated sequence; gimbal-lock behaviour tested near pitch = ±90° | Every supported orientation | Theorem + tested property |
| P-3.8 | **Two separate frame transforms.** Body FLU→FRD: T_b = diag(1, −1, −1) (180° about x). World ENU→NED: T_w = [[0,1,0],[1,0,0],[0,0,−1]] (180° about (1,1,0)/√2). Orientation: R_NED←FRD = T_w · R_ENU←FLU · T_bᵀ, Euler angles recomputed from it. Proper rotations, so vectors and pseudovectors both transform as T·x. **Positions also need the origin:** p^NED = T_w (p^ENU − o^ENU) using the declared world origin o and datum (bundle 01). Velocities, forces and moments are unaffected by origin translation. Geodetic conversions are out of scope unless declared. The docstring's two-sign claim is re-proved against these transforms. | Basis-vector mapping tests (north velocity, east position, forward force, roll rate, depth) and pipeline integration tests; never only T·T = I | Theorem + tested property; the conventions module freezes after this |
| P-3.9a | Fast ≡ canonical within tolerance on a designed domain | Designed domain | Tested property; code `shared` |
| P-3.9b | Formal Grönwall bound | Verified δ and a proven Lipschitz constant | Deferred (T3) |
| P-3.10 | Observed order 1 for forward Euler with substeps (`dynamics_model.py:63`); Richardson estimate and stability limit in the bundle | Actual implementation | Numerical diagnostic |
| P-3.11 | MuJoCo full override matches Strathe's integrator within P-3.10 error | "Integration backend" | Numerical diagnostic; code `shared` |
| P-3.12 | **Closed-form references** (single decoupled axis, constant applied force/torque, no actuator lag, no current, element-wise damping): (a) surge decay with linear damping; (b) linear + quadratic damping; (c) terminal velocity, the root of Lᵢv + Qᵢ\|v\|v + T = 0; (d) pure-yaw decay; (e) small-angle roll/pitch oscillation compared against the **damped** ω_d = √(k/I − (c/2I)²), never ω_n | Analytic special cases | Tested property; code-independent, derivation-shared |

Also: generate the `dynamics_model.py` docstring from the conventions module, and turn the 22-vs-50 root test into a migration test. P-3.5, P-3.8 and P-3.12 become the first cases of the golden suite (P-4.5).

**Exit gate:** every P-3 claim passes in scope. Completion test: the equations and their implementation agree within the declared scope.

---

## Phase 4: Reproducibility and compatibility (F-08, F-10, F-11, F-20 · STR-010/015/016)

- **Complete source snapshot** (tracked, untracked, submodules, generated code), or the run is `NOT_REPRODUCIBLE`.
- **Environment:** CPU, instruction set, BLAS, threads, OS, Python, NumPy/SciPy, simulators, `uv.lock`.
- **Science vs execution metadata:** hashes cover scientific artifacts only.
- **Checkpoint envelope:** resume refuses fingerprint mismatches.
- **Packaging:** `pyproject.toml`, pydantic declared, simulator extras.
- **CI:** one root command, counts and skip reasons, the root test and `test_c0_1_pose_source_equivalence.py` included.
  - **Authoritative Linux CI is Cloud Build** (`strathe-t1`, §2c).
  - The old Windows GitHub Actions workflow becomes an optional compatibility check (decision #18), never the merge gate.

**The authoritative execution environment (A-043):**
- **What it is:** the Linux x86_64 container image identified by its **digest**, running on a declared **machine series with a minimum CPU platform**, with declared thread settings.
- **Fixed for bitwise runs:**
  - single-threaded BLAS (`OPENBLAS_NUM_THREADS=1`);
  - a fixed `OPENBLAS_CORETYPE`, so the same kernels run on every host in the series.

  Floating-point results can differ between CPU generations (for example AVX2 versus AVX-512 code paths), so bitwise claims are scoped to one series.
- **The Mac (arm64) and the PC are development machines.** Their agreement with the cloud is a numerical-reproducibility check (P-4.2). It is never a source of authoritative results.

**Cross-platform tolerances, frozen before acceptance:**
1. Write an error budget.
2. Run characterization on separate inputs.
3. Freeze a tolerance per output.
4. Run the acceptance run.
5. On failure, investigate; never re-tune the tolerance.

**Golden suites, per capability and backend (replaces v5's single golden trace).** One trace can't show that every backend interprets frames, thrust directions, mass and inertia, current, angular velocity, sensor mounting, saturation and timesteps the same way.
```
golden/<suite version>/
  dynamics/   surge_decay/  yaw_decay/  coupled_motion/  current_relative_motion/  restoring/
  actuators/  forward_reverse/  saturation/  dead_zone/  inversion_round_trip/  allocation_priority/
  frames/     flu_frd/  enu_ned/  origin_offset/  near_gimbal_lock/
  sensors/    mounting_offsets/  timing_delays/
  comms/      lifecycle/  timing/  half_duplex/
  backends/   stand_in/  mujoco/  holoocean/      # which subsets apply, and each backend's tolerance
```
- **HoloOcean isn't in the image (A-087).** It isn't on PyPI, its licence is a EULA, and it needs a GPU. Its subset runs on the Mac outside the image, as development evidence, never as part of an official golden-suite pass.
- Each case declares its inputs, expected outputs, the capability it exercises, and a tolerance **per backend**:
  - `stand_in`: bitwise against the reference trace;
  - MuJoCo and others: within the integration error of P-3.10 / P-3.11.
- A backend may load a bundle under a capability only after passing that capability's applicable subset, recorded in bundle section 05 and in the support record.
- **Reference provenance for every case (A-025):** `analytic` (closed form, derivation recorded), `external` (independent tool or published data), or `self_reference` (a snapshot of Strathe's own output).
  - `self_reference` cases guard against **change** only. They are never evidence of correctness, because they would freeze a shared implementation mistake.
  - Every capability needs at least one `analytic` or `external` case before its record can say `supported`.
- Every backend bug found becomes a new case.
- The suite is versioned with the bundle schema.

| ID | Category | Meaning |
|---|---|---|
| P-4.1 | Bitwise reproducible | Identical scientific hashes from two independent Cloud Batch runs with the same image digest, machine series, CPU platform and thread settings |
| P-4.2 | Numerically reproducible | Within frozen tolerances (1) between two machine series in Google Cloud (e.g. Intel and AMD), and (2) between the cloud image and a local Mac run |
| P-4.3 | Experimentally repeatable | Statistically consistent independent reruns (RL) |
| P-4.4 | Resume with changed inputs is rejected | Tested property |
| P-4.5 | Every backend that claims a capability passes that capability's golden subset at its declared tolerance; a backend that fails is refused at load; every `supported` capability has at least one non-`self_reference` case | Tested property, T2 |
| P-4.6 | **Retry determinism:** a deterministic task killed mid-run (simulated preemption) and retried from its checkpoint produces bitwise-identical outputs; task seeds don't depend on the attempt number | Tested property, T2 |
| P-4.7 | **Provenance completeness:** every authoritative result's manifest has every §2c field; a result with an incomplete manifest is refused by the ledger tool | Tested property, T1 |

**Exit gate:** CLEAN_REFERENCE calibration passes P-4.1 (two cloud runs), and P-4.2 (a second machine series, and the Mac); P-4.6 and P-4.7 pass; `stand_in` passes golden suite v1.0 in Cloud Build. HoloOcean's subset is development evidence only (A-087).

---

## Phase 5: Reference vehicle validation (F-04, F-23 · STR-007/019)

### 5a. Confirmatory data
Only recordings with an empty data-use history count. Sources, in order: the physical track (5f), whose data we own; new partner sessions with written permission; never-scored reference sessions, **only if that dataset is `CLEARED`** (A-079). External datasets (§2e) can confirm that the *procedure* works on their own vehicles (P-5.6), but never validate the reference vehicle, because they come from a different one. If none exist, Phase 5 is non-confirmatory and `validation_status` stays `VALIDATION_PENDING`.

**What Phase 5 needs, and what exists (A-089).**
- **Needed:** at least n_C = 9 calibration sessions plus n_S = 20 sealed sessions, all **new**, on separate days, from **one** vehicle in one configuration. They should come from one campaign, because the conformal guarantee assumes calibration and sealed sessions are alike. Training sessions are needed on top of that. **That is at least 29 fresh sessions.**
- **Available today: none.** Every recording held has already been used (§2e), and no pool time or partner campaign is arranged.
- **Without them,** Phase 5 is non-confirmatory. The deliverable is then a bundle whose validation is labelled exploratory, and `validation_status` stays `VALIDATION_PENDING`. That is an honest result, not a failure of the plan.
- **The likely fit rating.** The README documents a known roll/pitch modelling gap that fits hide with heavy damping. A sensitive discrepancy test is expected to flag it. **So `FIT_CONDITIONAL` is the most likely rating for the first vehicle,** with the flagged channels named. `FIT_ACCEPTED` needs that gap fixed, which in turn needs deliberate roll and pitch manoeuvres.

**Sealed set, kept practical:**
1. Encrypt the archive and commit its hash.
2. A custodian (university partner or advisor) holds the key.
3. Freeze the model, evaluation code, thresholds, **regions and scope rule (5c)**, the envelope and its conformal threshold, and the predictive-interval scale (5e); commit their hashes.
4. Unseal once and log it.

Alternatively the partner runs the frozen evaluation. Data seen early is reclassified as used.

**Data rights:** written permission covering processing, storage, **the number and location of archive copies, what happens to fitted models if the data are withdrawn (class C, §2d), the deletion deadline,** **cloud processing and storage in the declared Google Cloud region**, derived models, publication and retention. For **confirmatory evidence that leaves the project**, the partner flight logs and pool recordings (A-082) need this written permission, and P-0.12 and P-0.15 to have passed (A-060, A-072). For internal testing they are already permitted (A-085).

### 5b. Preregistration
Committed before the refit:
- held-out units and cluster structure;
- **the session partition** (proper-training / conformal-calibration / sealed) and the random seed that drew it;
- the estimand and cluster weighting;
- **the scope option (A or B) and, for B, the regions**;
- metrics and thresholds from engineering requirements;
- exclusion rules;
- the primary and secondary analyses;
- the conformal method and level (5e);
- the S-level and evidence record sought.

No expected outcomes.

### 5c. Clusters, estimand, inference and scope
- **Unit:** the highest level with real independence (campaign or session/day).
- **G = 6 is a resolution floor, not a study size:** smallest two-sided sign-flip p = 2/2^G (0.0625 at G = 5, 0.031 at G = 6). The real G comes from a cluster-level power calculation; below it, results are exploratory.
- **Estimand:** the per-cluster paired loss difference dₖ, with cluster weighting preregistered (default: equal per cluster). The sign-flip test is exact under **symmetry of dₖ about its center**. The inverted interval is for that location (mean = median under symmetry), and the assumption is stated. It is a sign-flip permutation test, not a randomization test.
- **Secondary (pre-declared, never swapped in):** Diebold–Mariano with fully specified loss, horizon, windows or HAC bandwidth, per-axis handling and clustering. A paired cluster bootstrap only at larger G (G ≥ ~20 is a heuristic).

**Scope selection, fixed before unsealing:**

| Option | Rule | What a pass supports |
|---|---|---|
| **A. Fixed confirmatory scope** (recommended for the first reference vehicle) | The **whole** declared envelope is evaluated as one claim and must pass | The full scope statement; a fail means `VALIDATION_FAILED` for that scope |
| **B. Preregistered regions** | R regions named in advance (e.g. low/high-speed surge, low/high-speed yaw), each with its own acceptance rule, tested with **simultaneous inference** (Holm across R, or simultaneous confidence bounds) | Only regions passing their **corrected** criteria support confirmatory regional claims. The scope is their union, as computed by the pre-written rule |

Anything else, such as dropping failing regions without correction or redrawing region boundaries after seeing results, is **exploratory**.

**Option B costs clusters.** Each region needs its own clusters with data in that region, and the floor rises with R: at α/R, the sign-flip floor is G ≥ 7 for R = 2, G ≥ 8 for R = 4, G ≥ 9 for R = 8. With few sessions, Option A is the honest choice.

A result that leads to modifying the uncertainty model needs **fresh** confirmatory data.

### 5d. Three metrics
| Metric | Question it answers |
|---|---|
| Skill vs zero-motion | Beats a trivial baseline? |
| Absolute error vs an engineering threshold | Good enough to use? |
| Improvement vs the uncalibrated spec model | Calibration adds value? |

Each is reported per region (if Option B), speed range, rate range, maneuver type, horizon, payload and current.

### 5e. Envelope, extrapolation and predictive intervals: valid conformal calibration

**Envelope variables for the initial scope (the declared list):**
- **Categorical gates** (a mismatch means out of envelope): vehicle configuration (frame, ballast, buoyancy foam), payload configuration, tether attached and length class, actuator health, sensor configuration, water type (fresh/salt) and declared density.
- **Continuous features** (state–control pairs): u, v, w, p, q, r, roll, pitch, commanded wrench, battery voltage, measured current where available, depth, and proximity to boundaries (surface, floor, pool walls) where logged.

**Why v5's construction was not valid.** v5 scored each training session by leaving it out and comparing it with the other sessions. Two things break the guarantee:
- Each calibration score used a *different* reference population, while a new session is scored against *all* of them, so the score function differs between calibration and use.
- The calibration scores share reference data, so they aren't exchangeable with a new session's score.

**The method: split conformal over three session roles** (assigned in the split manifest by a preregistered random seed, stratified by campaign where campaigns differ):

| Role | Used for | Never used for |
|---|---|---|
| **Proper-training sessions P** | θ; normalization scales (MAD per feature, using nearest-rank medians, floored at sensor resolution); the shrinkage-Mahalanobis view; the kNN reference population (session-balanced, thinned at the residual decorrelation time); the score function; the shape of the uncertainty-inflation model | Calibrating any threshold |
| **Conformal-calibration sessions C** (n_C of them) | The joint threshold q (envelope and predictive intervals) | Fitting θ, scales, references or score function |
| **Sealed sessions** | Evaluation, once | Anything before unsealing |

- **θ is fit on P only.** If θ also used C, C's prediction errors would be in-sample, and conformalized predictive intervals would be too narrow. The final bundle ships the θ fit on P.
- **The price is training data**, and the partition is decided in the preregistration (decision #13).
- **Windows and missing data, frozen before Phase 5 (A-044).** A missing output must never make the score easier to pass. These rules apply identically to P, C and the sealed sessions.
  - **Construction:**
    - Window start times t₀ fall on a regular stride Δ_w along the session's `OBSERVED` timeline. The default is Δ_w = h_max, the longest declared horizon.
    - **The initial state is causal (A-046).** It comes from the declared state estimator run **forward only**, using measurements at times ≤ t₀, with its tuning fitted on P. A smoother, or any estimate that uses data after t₀, is forbidden: it would let the window's own future make its prediction look better.
    - **Matching measurements, with a local, per-channel tolerance (A-046).** For each declared output j and horizon h, the target time is t₀ + h.
      - Δ_j,loc(t) is the nearest-rank median of the 10 inter-sample intervals of channel j closest to t, within the segment. If fewer than 3 intervals are available, there is no match.
      - The tolerance is τ_j(t) = ½·Δ_j,loc(t). The match is the sample of channel j nearest to t₀ + h, provided it is within τ_j. An exact tie goes to the earlier sample.
      - There is no match if a gap (Phase 1 definition) lies within [t₀ + h − τ_j, t₀ + h + τ_j]. There is never interpolation.
      - v7.1's single "±½ sample period" was ambiguous for irregular and multi-rate channels.
    - **The prediction is evaluated at the matched sample's actual time t_s,** not at the nominal t₀ + h. The model is propagated exactly to t_s, and σ and g use the actual horizon t_s − t₀, which is recorded. This removes the bias a timing mismatch would otherwise add to the error.
  - **A window is valid only if all hold:**
    - [t₀, t₀ + h_max] lies inside one segment, with no gap, reset or invalid flag;
    - the timeline is `OBSERVED` (windows on `NOMINAL` timelines are exploratory only);
    - the initial state is valid;
    - **every declared output has a valid measurement at every declared horizon.**
  - **Invalid means invalid as a whole.** A window missing any required output at any horizon is not scored. The max in s_kt is **never** taken over only the outputs that happened to be available.
  - **Session eligibility:** a session is scored only if it has n_k ≥ 10 valid in-scope windows **and** a valid-window fraction f_k ≥ f_min (default 0.8) among its scheduled in-scope windows. Exclusions depend only on data validity, never on errors or scores, and every exclusion is recorded with its reason.
    - **Why exchangeability survives:** eligibility is a function of each session's own validity pattern, applied identically to every session. So eligible sessions remain exchangeable with each other, and the conformal guarantee applies to a new **eligible** session.
    - Ineligible sessions are counted and reported. The guarantee says nothing about them.
  - **Missingness audit with a deterministic scope reduction (A-046).** v7.1's trigger (a standardized mean difference above 0.25) could detect that missingness concentrates somewhere, but it didn't say which region to remove. Now the region is defined in advance.
    - **Envelope cells:** preregistered bin edges, in physical units, for each continuous scope feature (for example |u|, |r|, depth and commanded-wrench magnitude per axis), crossed with maneuver type. The bins are fixed before any Phase 5 data are seen.
    - **Cell of a window:** determined from the causal state estimate at t₀ and the logged commands over [t₀, t₀ + h_max]. Both exist whether or not the outputs are missing.
      - If the state estimate is invalid at t₀, the commands alone decide.
      - If they don't determine a unique cell, the window is `unassignable`.
    - **The rule, applied to P alone (A-052), and frozen before any calibration score is computed:** for each cell, v_c = valid windows / scheduled windows, counted in P.
      - A cell is **in scope** only if P has ≥ 20 scheduled windows, ≥ 20 valid windows and v_c ≥ 0.8 there.
      - Every other cell is **removed from the scope statement**: either missingness is concentrated there, or P holds too little evidence.
      - If more than 5% of P's scheduled windows are `unassignable`, the audit is incomplete, and P-5.3 is exploratory.
    - **Why P alone.** v7.2 used P ∪ C. C's validity patterns would then help choose the scope whose threshold C's scores calibrate. That is selection involving the calibration set, and it breaks the exchangeability split conformal relies on, even though it used validity rather than errors.
      - With the cell set a function of P only, C and every future session face a **fixed score function over a fixed scope**, and the split-conformal argument holds as written.
      - **Alternative (decision #20):** a separate set of scope-screening sessions, used for nothing else.
    - **Applying the frozen scope:** windows in out-of-scope cells are not scored, in C and in the sealed sessions alike, by the same rule, and are recorded. Session eligibility is then evaluated on in-scope windows. The rule uses validity and the cell map only, never errors or scores.
    - **C's own missingness is reported, never used.** After q is fixed, the cell valid fractions in C are reported. A cell where C shows heavy missingness that P didn't is listed as a **scope warning** in the bundle. It changes neither the scope nor q.
    - The standardized-mean-difference comparison is still reported, as a description of which features drive missingness. It no longer decides anything.
    - A sensor that drops out during aggressive maneuvers must not make the model look calibrated there.
  - **Sealed set:** if more than 20% of sealed sessions are excluded, P-5.3 becomes exploratory.
- **Scores are defined exactly, and calibrated jointly (A-019).** Two quantities are calibrated: envelope distance and predictive error. Calibrating each separately at level 1 − α gives each its own marginal guarantee, but **not** both at once: two 90% guarantees give only 80% jointly by the union bound. So the primary method uses **one joint score**.
  - **Per-window predictive score:**
    - For window t of session k: s_kt = max_{j,h} \|e_{k,t,j,h}\| / (σ_{k,t,j,h} · g(d_{k,t})).
    - j runs over the declared outputs (axes) and h over the declared horizons.
    - σ is the model's predicted standard deviation; g is the frozen uncertainty-inflation function of the distance d (fitted on P).
    - The max makes the event explicit: **all** declared outputs and horizons are within their intervals at once.
  - **Per-window envelope score:** d_kt = mean distance from the window's state–control features to the k nearest reference samples (k preregistered).
  - **Normalization, frozen on P:**
    - D_ref is the nearest-rank median (the ⌈n/2⌉-th smallest) of the P-internal leave-one-session-out window distances. It is used only as a fixed scale; validity does not depend on it being optimal.
    - The predictive score is already dimensionless.
  - **Joint window score:** w_kt = max(d_kt / D_ref, s_kt).
  - **Session score:** with n_k **valid, in-scope** windows in eligible session k, S_k = the ⌈0.90·n_k⌉-th smallest of their w_kt (the nearest-rank 90th percentile). This defines the **within-session requirement** (preregistered, default 90%): S_k ≤ q means at least ⌈0.90·n_k⌉ of the session's **valid, in-scope** windows have w_kt ≤ q.
  - **Minimum windows:** a session needs n_k ≥ 10 valid in-scope windows to be scored (preregistered), so that the 90th percentile is not simply its maximum by accident; shorter sessions are excluded by a rule fixed beforehand.
  - **Threshold:** q = the ⌈(n_C+1)(1−α)⌉-th smallest of the n_C calibration scores S_k.
  - **Deployed:**
    - envelope warning when d / D_ref > q;
    - predictive intervals are σ·g(d)·q.

  The same q serves both.
- **Option B, separate thresholds (allowed if preregistered):** separate envelope and predictive scores, each calibrated at its own level, with α_env + α_pred ≤ α. This gives a conservative joint guarantee of at least 1 − α. Option A (the joint score) is the default, because it gives the bundle one statement about whether a whole operating condition is inside its evidence.

**What is guaranteed, stated exactly:**
- **Two levels, two percentages:**
  - the **within-session requirement**: at least 90% of an eligible session's **valid, in-scope** windows have every output and horizon inside its interval *and* lie inside the envelope;
  - the **across-session guarantee**: at least 1 − α of future **eligible** sessions meet that requirement.
- **The denominator is the valid windows, not the scheduled ones (A-046).**
  - Example: a session with 100 scheduled windows, 80 of them valid. Passing means at least ⌈0.9 × 80⌉ = 72 valid windows meet the requirement. That is 72% of the scheduled windows, not 90%. The other 20 are unknown, not failed.
  - In general, an eligible session with valid fraction f_k is known to pass on at least 0.9·f_k of its scheduled windows: 0.72 at f_min = 0.8.
  - The bundle reports f_k for every session alongside this floor, and never describes the 90% as applying to all scheduled windows.
- **The guarantee:** for a new eligible session exchangeable with the eligible calibration sessions, P(S_new ≤ q) ≥ 1 − α.
  - The probability is *marginal*, over the draw of the calibration sessions and the new session.
  - Without ties it is at most 1 − α + 1/(n_C+1).
- **It does not cover:**
  - any particular window;
  - coverage conditional on an operating condition or region;
  - sessions from a different population (a new campaign, a changed vehicle).
- **Exchangeability is an assumption.** The preregistration states it. If campaigns differ materially, the guarantee is claimed per campaign, or not at all.

**The achievable level is limited by n_C:** α ≥ 1/(n_C+1). With 4 calibration sessions the finest level is 80%; 90% needs ≥ 9; 95% needs ≥ 19. The bundle states the level actually achieved. With few sessions the threshold is crude, and it says so.

**Alternative, only with its own proof:** a cross-conformal / CV+-type threshold that reuses all non-sealed sessions. The reference result (Barber, Candès, Ramdas and Tibshirani, 2021) guarantees **1 − 2α**, not 1 − α. It is used only if a ledger theorem entry adapts that result to this session-level score, and it is always labelled with its own guarantee. Plain leave-one-session-out is **never** called split conformal.

**Tested on the sealed set, never adjusted by it:**
- warnings fire where they should;
- error grows with distance as frozen;
- the scope is supported;
- **P-5.3, predictive coverage, testing exactly the conformal claim (A-020):**
  - **Session outcome:** for each **eligible** sealed session k, Zₖ = 1{Sₖ ≤ q}, i.e. whether the session met the within-session requirement on its valid, in-scope windows. Ineligible sealed sessions count toward the 20% limit above.
  - **Claim tested:** P(Z = 1) ≥ p_req, i.e. a new session from the declared population meets the within-session requirement with at least probability p_req.
  - **Test:** exact one-sided 95% Clopper–Pearson lower bound on ΣZₖ out of n_S. The unit is the **independent session**.
  - **Sized so a correct method passes (A-086).** If the conformal method is exactly right at a 90% level, each sealed session passes with a probability that varies around 0.9. With n_C = 9, requiring **every** sealed session to pass succeeds only 50% of the time with 9 sessions, and 24% with 29. So n_C, α, n_S and p_req are chosen together, and some failures are allowed. Probability that an exactly correct method passes, at α = 0.10:

    | p_req | n_C | n_S = 10 | 15 | 20 | 30 | 40 |
    |---|---|---|---|---|---|---|
    | 0.6 | 9 | 0.74 | 0.77 | **0.80** | 0.90 | 0.92 |
    | 0.6 | 19 | 0.73 | 0.78 | **0.81** | 0.94 | 0.96 |
    | 0.7 | 9 | 0.47 | 0.62 | 0.69 | 0.75 | 0.78 |
    | 0.7 | 19 | 0.42 | 0.59 | 0.68 | 0.76 | **0.81** |
    | 0.8 | 9 | 0.00 | 0.37 | 0.31 | 0.56 | 0.57 |

  - **The default:** p_req = 0.6, with n_C ≥ 9 and n_S ≥ 20. p_req = 0.7 needs n_C ≥ 19 and n_S ≥ 40. A demonstrated pass rate of 0.8 isn't reachable with tens of sessions at a 90% level.
    - If sealed sessions are clustered (several on one day or campaign), the unit becomes the cluster, Z is defined per cluster (all of its sessions pass), and the preregistration says so.
    - Windows are **never** counted as independent observations: overlapping windows within a session are one unit.
  - **Pass:** the lower bound ≥ p_req (preregistered, decision #15). A pass sets `uncertainty.predictive = VALIDATED_FOR_SCOPE`, and the report quotes the **lower bound**, not the point estimate.
  - **Few sessions limit what can be shown,** even when every session passes:

    | Sealed independent sessions, all passing | 95% lower bound on P(Z = 1) |
    |---|---|
    | 5 | 0.549 |
    | 10 | 0.741 |
    | 15 | 0.819 |
    | 20 | 0.861 |
    | 29 | 0.902 |

    Showing ≥ 0.9 takes **29** sealed sessions with no failures, ≥ 0.8 takes 14, and ≥ 0.7 takes 9. An underpowered result is reported as such; window counts never stand in for sessions.

A failure follows 5c's pre-written rule.

**Scope statement, the only allowed form:** *"Calibrated for the documented BlueROV2 Heavy configuration, this sensor suite, this maneuver envelope [and these regions], these horizons: core S2; evidence: external real-data, confirmatory; statuses fit / uncertainty (method, predictive) / validation as listed; joint envelope-and-prediction guarantee at session level 1−α with n_C calibration sessions, within-session requirement 90% of valid, in-scope windows in eligible sessions (≥ 80% of windows valid; per-session valid fractions reported); sealed-set lower bound as reported."*

### 5f. Physical validation track (parallel)
1. Documented configuration.
2. Bollard-pull thruster characterization, at several battery voltages (this feeds the 6A inversion tables).
3. Static and dynamic protocols (`FREE_DECAY_PROTOCOL.md`).
4. Logged commands, motion and sensors.
5. Sealed validation trials.
6. Simulated vs physical comparison.

This produces "controlled physical" evidence. It needs **actual vehicle access**: an outreach partner or your own pool time.

| ID | Claim | Kind |
|---|---|---|
| P-5.1 | Per-axis (and per-region under B) results on the three metrics, cluster-level inference as preregistered | Statistical, T2 |
| P-5.2 | `validation_status`, `uncertainty.predictive` and scope follow mechanically from P-5.1, P-5.3, the thresholds and the pre-written scope rule | Tested property, T1 |
| P-5.3 | Sealed-set session-level coverage: exact binomial on Zₖ = 1{Sₖ ≤ q} over independent sessions (above) | Statistical, T2 |
| P-5.4 | Conformal construction: on synthetic exchangeable sessions, the **joint** session-level coverage over repeated draws is ≥ 1 − α and ≤ 1 − α + 1/(n_C+1); calibration scores use one frozen score function; under Option B, the joint coverage is ≥ 1 − α_env − α_pred | Tested property (statistical), T1 |
| P-5.5 | Window rules (A-046): (a) perturbing every measurement after t₀ leaves the initial state x̂(t₀) bitwise unchanged; (b) measurement matching reproduces hand-built irregular cases (jitter, dropouts, a gap, an exact tie); (c) a window missing one output at one horizon is invalid as a whole; (d) the cell mapping and scope reduction reproduce hand-computed results; permuting the errors changes no exclusion (validity only); and changing C's or the sealed sessions' data changes no in-scope cell (P only, A-052) | Tested property, T1 |
| P-5.6 | **Does the procedure work on other vehicles? (A-077, A-080)** Over the preregistered list of **unique `vehicle_id`s** with class-D sealed sessions, with the procedure frozen: the number of vehicles that succeed, k of V, **and of designs, k_d of D,** each with the exact 95% lower bound on its pass rate. Every vehicle is named. Refusals and failures stay in V. No minimum is set in advance beyond the claim made: "works on at least X% of vehicles like these" needs the vehicle bound ≥ X, and a claim about vehicle **types** needs the design bound ≥ X | Statistical, T2; **after** the reference vehicle's Phase 5, and not required for it |

**Exit gate:** a hashed bundle with all statuses and a capability record, produced by a Cloud Batch job with a complete manifest, and reproduced by a second cloud run (P-4.1). Completion test: Strathe can defend one BlueROV2 Heavy model within a declared scope.

---

## Phase 6: Fleet evidence

**Eligibility** follows the §3 "What each use requires" table.

### 6A. Actuation (F-14 · STR-011)

**Five logged quantities:**
1. Requested wrench.
2. Continuous-thrust allocation.
3. Motor/ESC command.
4. Thrust predicted from the static curve.
5. **Delivered wrench** = B · (4).

The **optimal achieved wrench, the actuator allocation and the delivered wrench are three separate fields.** The first is unique for W ≻ 0; the second may not be; the third includes the inversion error. Test reports show all three.

**Capability:** `continuous_thrust_allocation`, a constrained static-thrust allocator. Exactness holds in the continuous bounded-thrust model only; it never inherits a hardware-realism label. Three separate claims: continuous feasibility; achievable after command mapping; propulsion validation (bollard pull).

| Effect | State |
|---|---|
| Thrust curves, asymmetry, voltage scaling, saturation | Modelled |
| ESC/motor lag, battery sag within a run, thruster–thruster and thruster–hull interaction | **Not modelled** (`thruster_model.py:68–70`) |
| Dead zones (inversion contract below), per-thruster variation, failed/degraded thrusters, unreachable combinations | To specify and test |

**Wrench normalization (forces and moments have different units).**
- **Normalize first:** W = P·N⁻¹, with N = diag(F_x^ref, F_y^ref, F_z^ref, M_x^ref, M_y^ref, M_z^ref).
  - **Both directions are computed (A-024):** τᵢ,max = max τᵢ and τᵢ,min = min τᵢ, each subject to the thruster bounds and the other five axes held at zero (two LPs per axis). Thrust asymmetry makes these differ.
  - N_ii = max(|τᵢ,max|, |τᵢ,min|). Both values are recorded in the bundle, and residuals are also reported relative to the authority **in the residual's own direction**, so asymmetry is never hidden.
  - If an axis has no authority with the others held at zero, it is reported as not independently controllable.
- **Then prioritize:** P holds dimensionless priority weights (default identity; e.g. raise yaw and heave).
- **Axes with no authority** are excluded from W, and their residual is reported.
- **Which axes have authority is computed from B, never asserted in prose (A-031).**
  - B comes from each thruster's declared position and direction in bundle section 01.
  - The authority report gives the rank of B, the singular values of N⁻¹B, and the per-axis LPs above.
  - **Expected, to be confirmed against the vehicle's actual B:** the manufacturer's technical reference lists five controllable axes for the standard 6-thruster BlueROV2 (surge, sway, heave, yaw and roll, roll coming from the two laterally offset vertical thrusters; no pitch) and six for the 8-thruster Heavy. v6.1's sentence that the standard frame has no roll authority was wrong, and is withdrawn.
  - **P-6.17:** for each supported frame, the computed controllable axes match the declared ones; a mismatch blocks the vehicle definition from loading.
- **Moment reference point:** moments are taken about the declared body origin. Any conversion to CG is declared.
- **Stage-2 weights:** R is normalized the same way, by each thruster's maximum thrust in the relevant direction (forward and reverse differ).
- **P-6.16 unit invariance:** expressing forces in kN and moments in N·mm leaves the allocation unchanged.

**The allocator, lexicographic in both branches:**
- **Stage 1, best achievable wrench:** J* = min_{u_min ≤ u ≤ u_max} ‖W(Bu − τ_req)‖², W ≻ 0; τ* = Bu*.
  - τ* is unique: the achievable set is convex and the objective is strictly convex in τ.
  - If W is singular (axes with no authority), the remaining axes are tie-broken second by minimizing their deviation from τ_req.
  - When exact allocation exists, J* = 0 and τ* = τ_req, confirmed by an LP feasibility check.
- **Stage 2, preferred allocation:** min ‖R(u − u_pref)‖² subject to ‖N⁻¹(Bu − τ*)‖∞ ≤ ε_eq and the bounds. If the equality is numerically delicate, use ‖W(Bu − τ_req)‖² ≤ J* + ε_J.
- **Every tolerance lives in normalized wrench coordinates:**
  - ε_eq;
  - the LP feasibility tolerance;
  - KKT residuals.

  Each is applied to N⁻¹(·). The unit-invariance test (P-6.16) therefore covers the acceptance checks as well as the optimization.

**The thrust-curve inversion contract (IC-1 to IC-10, all tested by P-6.13).** A continuous allocator can be exactly right while the command mapping still delivers a different wrench. This contract governs steps (2) → (3) → (4) of the five-step path. (It was present in v6; A-022 numbers it so it can't be lost in copying.)

| # | Requirement | Specification | Test |
|---|---|---|---|
| IC-1 | **Branches** | Per thruster and tabulated battery voltage: a reverse branch [c_min, c_db⁻] with thrust in [t_min, t_db⁻], t_db⁻ < 0; a dead band [c_db⁻, c_db⁺] with thrust 0; a forward branch [c_db⁺, c_max] with thrust in [t_db⁺, t_max], t_db⁺ > 0. Branches may differ in slope and range. Expected shape: a T200 on its ESC, typically 1100–1900 µs, neutral 1500 µs, dead band roughly ±25 µs; the bundle's measured curves decide | Curves load into exactly three segments |
| IC-2 | **Monotonicity, and failure handling** | Each branch strictly monotonic in command; flat stretches only inside the declared dead band. A non-monotonic branch is **rejected at load**, with the offending points named; it is never smoothed silently | Deliberately non-monotonic curves are refused |
| IC-3 | **Neutral** | Thrust 0 → neutral command c₀; c₀ → thrust 0, exactly | Both directions |
| IC-4 | **Asymmetric dead band** | c_db⁻ and c_db⁺ independent; neither assumed symmetric about c₀ | Curves with asymmetric dead bands |
| IC-5 | **Unreachable thrusts** | (0, t_db⁺) and (t_db⁻, 0) are unreachable because the ESC jumps from 0 to t_db±. A desired thrust there maps by a preregistered rule (nearest reachable value; ties go to 0) and is flagged. The bundle lists unreachable intervals per voltage | Every unreachable request flagged, mapped per rule |
| IC-6 | **Saturation** | Requests beyond t_max or t_min clamp to the limit and are flagged | Both limits |
| IC-7 | **Voltage** | Linear interpolation between tabulated voltages; outside the table, clamp to the nearest table voltage and flag; never extrapolate | Lowest, highest and off-table voltages |
| IC-8 | **Command quantization** | Commands are integers in the ESC's unit (e.g. 1 µs); the quantum Δc is declared per thruster | Outputs always on the quantum grid |
| IC-9 | **Round-trip tolerance**, not bitwise | Thrust → command → thrust within ε_t ≥ ½·(maximum branch slope)·Δc + the interpolation error; command → thrust → command within ε_c on strictly monotonic parts; both declared | Dense sweeps over each branch at every tabulated voltage |
| IC-10 | **Branch transitions** | c_db± ± one quantum; neutral; reverse-to-forward crossing between consecutive steps (no spurious intermediate command); both saturation edges | Each case explicitly |

**Consequence for the wrench:** each step logs the difference between the continuous allocation's wrench (from step 2) and the delivered wrench (step 5). That difference is the dead-band, saturation and quantization error, and the bundle states its typical magnitude over the envelope.

| ID | Claim | Kind |
|---|---|---|
| P-6.1 | Every command respects its asymmetric bounds | Tested property, T1 |
| P-6.2 | Reported residual = τ_req − delivered wrench (5), exactly | Tested property, T1 |
| P-6.3 | Exact allocation (continuous model) when the LP finds the request feasible: ‖N⁻¹(Bu − τ_req)‖∞ ≤ ε_eq. Regression tests: B = [1 10], 0 ≤ u ≤ 1, τ = 10.5 (exact u = [0.5, 1]); and B = 1, λ = 1, where a single-objective QP returns u = 0.5 | Tested property + numerical diagnostic, T1 |
| P-6.4 | Infeasible requests: the Stage-1 residual is minimal for W, to solver tolerance (KKT residual and duality gap); Stage 2 doesn't change the continuous wrench beyond ε_eq | Numerical diagnostic, T1 |
| P-6.5 | Legacy allocator: delivers τ_req only when its minimum-norm allocation is within bounds; otherwise reports the residual; never reports a scaled wrench as delivered-as-requested | Tested property, T1 |
| P-6.6 | A vehicle-realistic run without an actuator spec is rejected | Tested property, T1 |
| P-6.13 | The inversion contract IC-1 to IC-10, each with its test as listed | Tested property, T1 |
| P-6.16 | Unit invariance of the allocation **and of every acceptance verdict** (above) | Tested property, T1 |
| P-6.17 | Controllable axes computed from B (rank, normalized singular values, per-axis two-sided LPs) match the vehicle definition's declared axes; standard BlueROV2: 5 (no pitch), Heavy: 6, each confirmed from its own B | Tested property, T1 |

### 6B. Communications (F-06 · STR-014)
- One packet interface over both channel models.
- **Declared approximation:** transmission-time positions and a constant speed of sound (`acoustic_network.py:278`).
- **Lifecycle:** one packet per receiver per logical message, with immutable IDs.
  - In progress: `CREATED`, `QUEUED`, `TRANSMITTING`, `IN_FLIGHT`, `PROCESSING`.
  - Terminal: `DELIVERED`, `DROPPED_COLLISION`, `DROPPED_HALF_DUPLEX`, `DROPPED_RANGE`, `DROPPED_LINK`, `SUPERSEDED`, `EXPIRED`.

| ID | Claim | Kind |
|---|---|---|
| P-6.7 | Arrival ≥ transmit start + airtime + d(transmit-time positions)/c | Tested property, T1 |
| P-6.8 | Half-duplex: TX and RX never overlap | Tested property, T1 |
| P-6.9 | Lifecycle conservation, including in-flight at episode end and per-receiver fan-out | Tested property, T1 |
| P-6.10 | Same seed → identical packet event log | Tested property, T1 |
| P-6.15 | **FleetEnv integration.** (1) `FleetEnv` obtains all communication behaviour through the shared packet interface; an instrumented test fails if any delivery bypasses it. (2) The simple point-to-point model is selectable. (3) The shared acoustic model is selectable. (4) Training and evaluation use identical timing, loss and delivery semantics for the same configuration (same event log for the same seed). (5) There is no hidden fallback: an unknown or missing network configuration is an error, never a silent default to the legacy channel. (6) **Historical consistency, not reproduction (A-027).** The original benchmark (`fleet_v2_belief_to_success`, commit 1f4460f) ran with uncommitted changes that were never saved, so its source can't be reconstructed. Its outputs are archived as `HISTORICAL_REFERENCE` evidence. A legacy-compatibility mode is compared with them within a preregistered tolerance, and the result is labelled `historical_consistency`, a status distinct from P-4.1 / P-4.2 / P-4.3. A new clean fleet run becomes the fleet `CLEAN_REFERENCE` | Tested property, T1 |

Until P-6.15 passes, no document says the main fleet RL environment uses the acoustic network (F-06 stays open).

### 6C. Beliefs: isolation, matched randomness and the Q-A protocol
| ID | Claim | Kind |
|---|---|---|
| P-6.11 | No truth leakage between deliveries | Tested property, T1 |
| P-6.12 | No oracle: the fitted belief comes from a separate process using the public calibration API; truth files, hidden RNG state and evaluator artifacts are absent from its view | Tested property (file-access audit), T1 |
| P-6.14 | **Matched exogenous randomness** (below) | Tested property, T1 |

**Counter-based randomness, with full event identity.**
- **The key:** every exogenous random value comes from NumPy's Philox generator, keyed by the tuple (scenario_seed, episode_id, stream_name, simulation_step, agent_id, event_id, draw_index).
- **Hashing:** the tuple is hashed to the 128-bit key with SHA-256 over a canonical encoding. Never Python's `hash()`, which is salted per process.
- **No dependence on earlier draws:** a value depends only on its key, never on how many draws came before it.
- **Event identity** for events that a policy can cause, like messages: event_id = (sender, receiver, sender_sequence_number, attempt). Two arms therefore get identical draws for every event that exists in both. An event that exists in only one arm draws from its own keys and disturbs nothing else.
- **Separate streams** for initial conditions, currents and disturbances, sensor noise, and communication loss.

**P-6.14 checks four things:**
- (a) Action-independent streams (initial conditions, disturbances, per-sample sensor noise) are bitwise identical across arms for the same scenario.
- (b) Event-keyed draws agree for events common to both arms.
- (c) Injecting extra draws into one arm changes nothing else.
- (d) All keys used in a full experiment are distinct: no collisions.

Synthetic logs for the fitted belief carry deliberate mismatch (P-2.9).

**Belief roles:**

| Belief | Role in evaluation | Role in training |
|---|---|---|
| Generic | Baseline arm | **Primary training belief** |
| Independently fitted | The arm of interest | Only inside the deployment-plausible mixture (fallback) |
| Oracle parameters | Upper-bound arm | **Never trained on** |
| Deliberately mismatched | Robustness arm | **Never trained on** |

**Q-A (frozen policy), the confirmatory study:**
- **Primary protocol:** every frozen policy is trained with the **generic belief**, recorded in the policy manifest. One policy per actuation mode per seed:
  ```
  seed k ─┬─ policy trained in ideal_wrench       → evaluated under the 4 arms
          └─ policy trained in thruster_allocated → evaluated under the 4 arms
  ```
  The primary comparison is under `thruster_allocated`; `ideal_wrench` is the reference.
- **Estimand Q-A:** the paired seed-level difference in success rate between the fitted and generic arms, for a generic-trained frozen policy, on matched scenarios (P-6.14), over the population defined in 6D.

**Two separate distribution checks (replaces v5's single check).** Comparing raw training observations with evaluation observations is confounded: training rollouts come from a *changing* policy, so a difference could be learning, not the belief swap.

| Test | Question | Reference | Compared against | Interpretation |
|---|---|---|---|---|
| **A. Belief-induced shift** | How much does swapping the teammate belief change what the policy observes? | The frozen policy under the **generic** arm | The same frozen policy under the **fitted** arm (also oracle, mismatched), on identical scenarios and exogenous randomness | **This measures the treatment, not a flaw.** It is reported per arm, so a belief effect can be read alongside how much it changed observations |
| **B. Training-support shift** | Is the frozen policy being deployed outside the conditions it was trained on? | The **final frozen policy, deterministic**, under its training belief (generic) on fresh scenarios from the **training** sampler. A secondary reference is the last 10% of training rollouts (after the return plateau), labelled policy-mixed and stochastic | Each evaluation arm's observations | **This is the validity check.** A material shift for an arm means that arm's result is "out of training support" |

**Both tests:**
- **Classifier:** gradient-boosted trees with fixed hyperparameters.
- **Class balance:** equal subsampling per episode.
- **Cross-validation grouped by scenario,** so both arms' episodes of a scenario stay in the same fold and scenario identity can't leak.
- **Material-shift margin:** AUC 0.60.
- **Power:** a simulation with a known shift at the margin must show ≥ 80% detection at the planned episode count.
- **Support coverage,** alongside the classifier: the fraction of evaluation observations whose kNN distance to the reference exceeds the reference's own nearest-rank 99th-percentile distance, computed on a held-out half of the reference.
- **Outcomes:** "no material shift detected within the test's sensitivity", "material shift detected" or "inconclusive". Never "identical".

**Fallback, decided in the pilot (exploratory) and frozen before the confirmatory run:**
- **Trigger: Test B** shows material shift for the **fitted** arm. Test A shifting is expected and never triggers it.
- **Then:** policies are trained on a **deployment-plausible mixture**: the generic belief plus fitted beliefs from bootstrap-resampled proper-training subsets, i.e. models a customer could realistically run. **No oracle, no deliberately mismatched belief.**
- The resulting policy is a **different experimental population**, with estimand Q-A′ ("for a mixture-trained frozen policy"), reported as such and never pooled with Q-A.
- For the oracle and mismatched arms, a Test B shift labels that arm's result "out of training support", not a belief effect.

**Q-B (per-belief training):** a separate, later study with paired training seeds, never merged with Q-A.

### 6D. Statistics
**Two estimands, declared separately:**

| Estimand | Definition | Inference | What it supports |
|---|---|---|---|
| **Fixed benchmark** (primary for the first confirmatory study) | K scenarios drawn **once** from the declared sampler with a published seed, then frozen | Over policy seeds: paired seed-level differences, each averaged over the K scenarios | "On this benchmark suite" |
| **Scenario population** (secondary) | The expectation over the population defined by the scenario sampler (version recorded) | A crossed design, seeds × scenario clusters (scenarios sharing an environment configuration). Analysed by a **pigeonhole two-way bootstrap** (Owen, 2007) that resamples seeds and clusters independently, or a crossed random-effects model, preregistered. Needs enough clusters as well as seeds (≥ ~20 as a heuristic) | "Over environments and disturbances like these" |

The README states which estimand a number belongs to. A fixed-benchmark result is never described as a population result.

**Pilot and confirmatory scenarios never overlap (A-026):**
- The pilot uses its own scenario set, drawn with its own seed.
- The scenario sampler is frozen after the pilot. Then the **confirmatory seed is generated and its hash committed**, and the confirmatory benchmark is drawn from it.
- No confirmatory scenario is run or inspected before the confirmatory study.
- A test checks the two sets are disjoint.
- If the pilot leads to a sampler change, that change is an exploratory decision, made before the confirmatory seed exists.

- **Confirmatory:**
  - **One** primary hypothesis (Q-A, or Q-A′ if the fallback triggered): the fitted vs generic success rate under `thruster_allocated` in one prespecified communication condition, on the fixed benchmark.
  - At most 2–3 secondary hypotheses (the population estimand is one of them).
  - The unit is the paired seed-level difference.
- **Exploratory:** the full grid, labelled; no cell is claimed individually.
- **Order:**
  1. Preregister Δ.
  2. Run the **pilot** (~5 seeds per mode, behind the resource gate).
  3. Compute **conservative power** from an upper bound on s (s_up ≈ 1.56·s at n_pilot = 5, the one-sided 80% χ² bound) or by simulation.
  4. Freeze n.
  5. **Exclude pilot seeds** unless a blinded internal pilot is preregistered.

| Δ (points) | n using s ≈ 15 | n using s_up ≈ 23 |
|---|---|---|
| 15 | ~8 | ~19 |
| 10 | ~18 | ~43 |
| 5 | ~71 | ~171 |

(80% power, two-sided 5%. Illustrative; the script is in Appendix A.)

- **Compute:** T_total = N_seeds × 2 modes × T_train (× arms under Q-B) + N_episodes × T_episode + reruns + analysis. Known: 38,400 evaluation episodes took 1,288 s on 7 workers.

**Exit gate:**
1. 6A–6C T1 claims pass, including P-6.15.
2. The pilot is done and the training protocol is frozen.
3. The confirmatory study runs at the frozen n with an eligible model.

Otherwise it is exploratory. Completion test: fleet results show an independently fitted model's contribution under explicit actuation and communication assumptions.

---

## Phase 7: Claims match evidence (STR-001/036)

- The capability matrix is generated from the ledger and the structured support records: core S-level, records with scope, dependencies and golden subsets, evidence with qualifications, tiers, independence, and all statuses.
- The README cites ledger IDs only, and only claims whose `rights_status` is `CLEARED` (A-079).
- Generality is worded as §2e says, from vehicle and design counts (A-083).
- MuJoCo is described as a "full-override integration backend (P-3.11, code-shared)"; the thruster path as "`continuous_thrust_allocation` (static curves)". The acoustic network is named separately from the RL link until P-6.15 passes.
- `PRODUCT_VISION.md` is rewritten as capability / implementation / evidence / gap.

**Exit gate:** a script fails on any README claim citing a non-passing ledger ID, a support record outside its scope, a fleet number without its estimand, a claim whose data rights aren't `CLEARED` (A-079), or a count of datasets, sources, recordings or hours offered as evidence of generality (**P-7.1**, A-083). P-7.1 is tested on planted good and bad sentences; you read every outside statement as well, because a script can't catch every phrasing.

---

## 10. Workstreams and the customer-reproducibility test

| Workstream | Phases |
|---|---|
| Data engineering | 1, 2a |
| Physics and calibration | 2b–2e, 3 |
| Simulation and communications | 6A, 6B |
| Experimental validation | 5, 5f |
| Statistical evaluation | 2d, 5c, 5e, 6C–6D |
| Release engineering and cloud platform | 0 (incl. §2c), 4, 7 |

**Customer-reproducibility test:** someone else, on a clean machine, runs ingest → preflight → split → calibrate → identifiability → validate → report → export without editing source.

## 11. Execution sequence

| Stage | Work | Completion criterion |
|---|---|---|
| 1. Protect the existing research and stand up the cloud | Phase 0 with §2c, **start now** | You can name exactly which code and data produced each reference result, and CLEAN_REFERENCE re-runs in the cloud from its manifest |
| 2. Repair data and calibration | Phases 1, 2 (2a first) | An independent engineer can ingest a reference recording and get an honest calibration assessment |
| 3. Verify the physics engine | Phase 3 (parallel with Stage 2 where dependencies allow), Phase 4 | Equations and implementation agree in scope; cross-platform reproduction and golden suite pass |
| 4. Establish the reference vehicle | Phase 5, with 5f in parallel | One BlueROV2 Heavy model defended within a declared scope |
| 5. Integrate fleet simulation | 6A + 6B (incl. P-6.15) → pilot → power → Q-A; Q-B later if justified | An independently fitted model's contribution shown under explicit assumptions |
| 6. Defensible claims | Phase 7 | Every public claim traces to a passing ledger entry |

**When each amendment must be settled:**
- **Before Phase 0:** nothing. Phase 0 starts now.
- **Before the component is built:**
  - A-001 / A-002 / A-003: 2b, before the selection rule is coded;
  - A-004: §3 schema, before the bundle schema is written;
  - A-005 / A-011: 6C, before the pilot.
- **Within their phases:**
  - A-006 / A-007: 2c / 2d;
  - A-008: 6A;
  - A-009: 6B;
  - A-010: 6D;
  - A-012: Phase 4;
  - A-013 / A-014: Phase 0.
  - A-015 to A-018: Phase 2, before 2b/2c are coded;
  - A-019 / A-020: Phase 5, before the preregistration;
  - A-021: Phase 3;
  - A-022 / A-024: 6A;
  - A-023: §3 schema (Phase 0 skeleton);
  - A-025: Phase 4;
  - A-026 / A-027: Phase 6, before the pilot;
  - A-030 / A-033 / A-036: Phase 0 (notation, `nearest_rank()`, the appendix script);
  - A-034 / A-035: Phase 2, before 2b/2c are coded;
  - A-032: Phase 3;
  - A-031: before 6A, and before any vehicle definition is frozen;
  - A-040 / A-043: Phase 0;
  - A-038 / A-039 / A-041 / A-042: Phase 2, before 2b/2c are coded;
  - A-044: Phase 5 preregistration;
  - A-047 / A-048 / A-049: Phase 0, before the first authoritative cloud job;
  - A-045 / A-050: Phase 2, before 2c is coded and before P-2.12 is sized;
  - A-046: Phase 5 preregistration;
  - A-055 / A-056: Phase 0, before the first authoritative cloud job;
  - A-051 / A-053 / A-054 / A-057: Phase 2, before 2c is coded and before P-2.12 is sized;
  - A-052: Phase 5 preregistration;
  - A-060: Phase 0, and before any partner data are uploaded, except the encrypted first archive copy (A-095);
  - A-061 / A-062: Phase 0, before the first authoritative cloud job;
  - A-058 / A-059 / A-063: Phase 2, before 2c is coded and before P-2.12 is sized;
  - A-069: **the cloud copy of today's drive first** (A-084); the rest in Phase 0, before the first authoritative cloud job;
  - A-067: Phase 0, before two jobs may run at once and before any partner data are uploaded, except the encrypted first archive copy (A-095);
  - A-068: Phase 0, before the first authoritative cloud job;
  - A-070: when P-0.14 passes;
  - A-064 / A-065 / A-066 / A-073 / A-074 / A-075: Phase 2, before its acceptance criteria are frozen;
  - A-071: Phase 0, with the archive;
  - A-072: Phase 0, before any partner data are uploaded (except the encrypted first archive copy, A-095) and before any Bucket Lock; the class C terms go into partner agreements **now**;
  - A-076: Phase 0, with the coordinator;
  - A-077: registry and rights emails now; wave 1 after Phase 1's exit gate; P-5.6 after Phase 5;
  - A-078: now;
  - A-079: the `UNRESOLVED` marking **now**; the email, the second baseline and the decision before the first outside use (A-085);
  - A-080: the vehicle records now; the list of vehicles when P-5.6 is preregistered;
  - A-081: before any source passes G2;
  - A-082: now, before the external records;
  - A-083: now, for every outside statement; the script in Phase 7;
  - A-084: now, as Phase 0's first step;
  - A-085: now;
  - A-086: before the Phase 2 and Phase 5 preregistrations;
  - A-087: Phase 0;
  - A-088, A-089: now;
  - A-090: now; the kill switch is already built.
  - A-091: now, with Phase 0 step 6.
  - A-092: now, with P-0.2 (T0-05).
  - A-093: now; T0-18 is dropped.
  - A-094: with T0-01 (the first copy); the second check once `sa-archive-open` and `sa-archive-restricted` exist.
  - A-095: with T0-01; when T0-04 writes each partner's record, it says `archive_copies: allowed` only if the written agreement covers archive copies, citing its date and SHA-256.

**What may start when (A-070):**

| Workstream | Status |
|---|---|
| Second copy of the existing drive | **First** |
| Ledger, repository fixes, deterministic builds, data identity and splits | Start now |
| Calibration correctness through T1 | Start as soon as `strathe-t1` reports; doesn't wait for the coordinator |
| Cloud coordinator and reservations | In use after P-0.11 |
| Partner data in the cloud, for testing | After P-0.12, encrypted (A-084, A-085). The encrypted first archive copy in `strathe-store` comes first (A-095) |
| Engineering and testing on the reference and partner data | Continue, marked `UNRESOLVED` (A-085) |
| Commercial claims or customer bundles resting on the reference dataset | **Blocked** until it is `CLEARED`, or replaced (A-079) |
| External data: registry and rights emails | Start now |
| External data: downloads and conversion | After Phase 1's exit gate and the second copy, two sources at a time |
| Multi-vehicle study (P-5.6) | After the reference vehicle's Phase 5 |
| T2 studies | After P-0.13 and P-0.14 |
| Discrepancy testing | Held until A-064 to A-066 and A-073 to A-075 are built in and P-2.13 to P-2.15 pass |
| Fleet confirmation | After a validated vehicle model |

Resource gates sit before the P-2.6 study, the fleet pilot and the benchmark.

## 12. Failure and rollback policy

- **A new calibration is worse than LEGACY:** published with its statuses; legacy archived.
- **The allocator misbehaves:** the legacy mode stays; promote only after the suite passes.
- **Cross-platform runs exceed tolerance:** investigate; frozen tolerances never change.
- **A schema migration breaks an old experiment:** revert, and keep old readers.
- **A backend fails its golden suite:** it is refused at load, and marked unsupported in its support record.
- **A sealed set is seen early:** reclassify it as used.
- **Validation fails:** apply the pre-written scope rule (5c) or fail. A new uncertainty model needs fresh data.
- **A cloud job fails:**
  - Infrastructure failures (preemption, host maintenance) are retried from checkpoints, up to the declared count.
  - A test failure is **never** retried.
  - Partial outputs without a manifest are not citable.
- **A job reaches its deadline or its hard ceiling:** the watchdog cancels it within L_watch, and it is not citable. The resource-gate pilot is redone. The job is re-sized **before** resubmission, never trimmed after looking at partial results.
- **Actual cost exceeds W:** the worst-case bound itself is wrong (a missed resource, a price change, or a cancellation slower than L_watch). No job of that type runs until the cause is found and the bound corrected.
- **A job is found whose reservation was released, or a dataset is read by an identity that shouldn't have access:** an incident. The job is cancelled or the access revoked, and P-0.11 or P-0.12 is re-run before new submissions.
- **The archive drive fails, is lost, or shows a mismatch:** the other copy becomes the only one, so no cloud data is deleted and nothing is moved off any device until a replacement copy is verified. A lost drive holding partner data is also reported to that partner, even though it was encrypted.
- **A partner asks for deletion:** the §2d procedure runs. Dependent claims become `EVIDENCE_WITHDRAWN`, and are never quietly kept.
- **Deleted data reappear** (from a drive, a cache or an old copy): an incident. They are deleted again, the partner is told, and P-0.15 is re-run.
- **A fit is marked `prior_conflict`:** the affected channels are `NOT_ASSESSED`. The prior is corrected only from evidence outside the held-out data, by an amendment, and the fit is repeated.
- **An external source's licence changes or turns out to be wrong:** the source is `BLOCKED_RIGHTS` at once, and claims that used it are reviewed as in a deletion.
- **The reference dataset's owners say no, or don't reply:** A-079's table decides, and `CLEAN_REFERENCE_B` takes over for everything that leaves the project.
- **Two listed vehicles turn out to be the same one:** V is reduced and the claim recomputed and republished. It is never left as it was.
- **An unregistered data file is found** on any machine: it is registered before its next use, and claims that used it are reviewed.
- **Someone sees a sealed external session early:** it becomes development data, and the vehicle drops out of P-5.6 unless enough sealed sessions remain.
- **The price table is wrong or stale:** no T2/T3 job is reserved until it is refreshed, and open reservations are recomputed.
- **A result isn't archived 14 days before the trial ends:** new jobs stop until the export has caught up.
- **A job reaches another job's files, or a token appears in a log:** an incident. Both jobs' results are non-citable until reviewed, and P-0.12 is re-run.
- **A disk or other resource outlives its job:** it is removed, its cost is charged to the allowance, and P-0.13 is re-run before new studies.
- **Batch runs more VMs than N_vm, or the unattributed project cost exceeds 10%:** no new studies are reserved until the cause is found and W or the attribution is corrected.
- **A cancellation takes longer than the measured L_watch:** L_watch is re-measured and every open reservation recomputed before new submissions are accepted.
- **A reservation transaction or the coordinator fails:** no job is created without a committed reservation; stuck leases are released by the watchdog.
- **The toolchain changes** (a new `toolchain.lock` entry): P-0.8 runs again before any image built with it is used for an authoritative result.
- **The Free Trial is about to end:** no job is reserved whose deadline falls after the trial's end date; moving to a paid account is a decision (#17), never an automatic continuation.
- **Two attempts of a deterministic task disagree:** a determinism failure (P-4.6). The job is not citable until the cause is found.
- **An agent obtains human credentials, approves a job, or submits around the runner:** a security incident. Credentials are revoked and rotated, and results from affected jobs are non-citable until reviewed.
- **A build is non-hermetic** (same SHA, different digest, a real defect since A-047 makes builds deterministic): the earlier digest stays authoritative. The cause (an unpinned base layer or package, a timestamp, an attestation) is found and pinned.
- **A cloud result disagrees with a local run beyond P-4.2 tolerances:** the cloud result stands, and the local environment is investigated.
- **Always:** legacy artifacts are tagged and never deleted, and every release names what it supersedes.

## 13. Deliberately deferred

New log formats and vehicle types that only an external dataset needs (§2e), hosted SaaS, multi-tenancy, sandboxed policy loading (F-12, F-13, STR-018, STR-025–027), heterogeneous N-agent RL, the full SB3 VecEnv contract (F-19), new middleware integrations, the moving manipulator, P-3.9b, T3 assurance, and Q-B until Q-A is done.

## 14. Decisions needed

| # | Decision | Recommendation | Needed by |
|---|---|---|---|
| 1 | F-03 selection rule | The 2b rule | Phase 2 |
| 2 | Accept changed numbers | Yes; legacy archived | Phase 1 |
| 3 | The T2 family and its size | Declared outputs from the influence analysis; start with 6 axes × 2 horizons × 4 strata (M_family = 48, **~2,000 fits**, A-086), widening to 8 strata only if the resource gate allows; p_min = 0.90; w_max from intended use | Phase 2d |
| 4 | Phase 5 thresholds (also the output scales s_y of 2d) | From engineering requirements, before the refit | Phase 2d |
| 5 | What a passing bundle certifies | The 5e scope statement plus its capability record and statuses | Phase 5 |
| 6 | Confirmatory data source and custodian | Data-use ledger first; then a partner (written rights) or your own pool trials; custodian: partner or advisor | Phase 5 |
| 7 | Scope option, G and cluster weighting | **Option A** for the first vehicle; G from cluster-level power (≥ 6 floor); equal weights | Phase 5 |
| 8 | Δ for the fleet study | The smallest improvement a customer would act on | Phase 6 pilot |
| 9 | Merge gate | **Decided 25 Dec 2026: the default.** The procedural script, checking Cloud Build's `strathe-t1` on the exact head, while you are the only contributor; GitHub Pro only with a second contributor | **Phase 0** |
| 10 | Q-A protocol | Generic training; deployment-plausible mixture fallback (generic + bootstrap-fitted beliefs), triggered by Test B only | Phase 6 pilot |
| 11 | Restart-agreement thresholds | The 2c defaults (2 SE; 10% of σ; \|Δχ²\| ≤ 1), confirmed in the Phase 2 preregistration | Phase 2 |
| 12 | Fleet estimand | Fixed benchmark primary; scenario population secondary | Phase 6 pilot |
| 13 | Conformal method and session partition | Split conformal with the **joint score** (Option A), a three-role partition, and a 90% within-session requirement on valid, in-scope windows of eligible sessions (A-046). Aim for n_C ≥ 9 (90% level); if sessions are too few, state the achievable level, or use a CV+-type method with its proven 1 − 2α guarantee | Phase 5 preregistration |
| 14 | Influence thresholds | I* = 0.1, U* = 0.25 relative to the output thresholds | Phase 2d |
| 15 | p_req for the sealed predictive test, and the sealed session count | **Chosen with n_C and α so that a correct method passes with probability ≥ 0.8 (A-086):** p_req = 0.6 with n_C ≥ 9 and n_S ≥ 20; or 0.7 with n_C ≥ 19 and n_S ≥ 40. With fewer sessions, the lower bound is reported as exploratory evidence | Phase 5 preregistration |
| 16 | Discrepancy-check thresholds | R²* = 0.05, plus ρ_c from the parameter-error bound E_c; one Holm family over both checks at family-wise 0.05; cross-fitting K = 5 by session, tests within each fold, merged by 2·mean; the complete cyclic group on standardized innovations, Besag–Clifford h = 10, B_max = 2,000; H_est = 5 × the estimator's slowest time constant; diagnostics: n_s ≥ 200 and ≥ 60 s, Hosking at lags 1–20 (level 0.01), variance ratio within [0.8, 1.25]; L_min = max(20·τ_dec, 60 s) for `approximate`; noise-floor κ = 2 with block bootstrap (B = 2,000); ρ_max = 0.05; parameter-error bound simultaneous over channels at a nominal 99% (198th of B = 199, on the largest scaled error) with a demonstrated joint minimum of 95%; `prior_conflict` at p < 0.01; prior region 95%, with 99.9% as the sensitivity report; equivalence margins ±0.1 (E1, E2) and c_h ≤ 0.25 (E3), confirmed by P-2.15; one segment per session for the exact label; floor source `reference_hover` if a motion reference is available, `redundant_hover` only with ≥ 4 sensors; leave-one-session-out ridge within each fold | Phase 2 |
| 17 | Google Cloud layout and spending | **Decided 25 Dec 2026: the defaults, inside the $300 credit only (A-090).** One project today (`strathe-remediation-plan`); the plan's projects are added in step 6, each covered by the kill switch. A trial-lifetime allowance of **$250**, of which a shared-overhead line ($25 since A-104, 30 Dec 2026, for the T1 builds) and the contingency reserve are held back; human approval for any job over **$25**; `max_concurrent_jobs` 2 in studies, 4 in CI; alerts at 50/90/100%. **No monthly allowance and no paid spending, ever:** what the credit can't cover isn't run in the cloud. **What T1 builds cost is added up in the ledger against the $25, and they stop at $20 (A-097, A-104)** | **Done** |
| 18 | Windows CI | Keep the GitHub Actions Windows job as an optional compatibility check, or retire it; never the merge gate | Phase 4 |
| 19 | P-2.12 Monte Carlo size | N = 3,000 per null scenario if the pilot's cost allows, otherwise 1,500 or 1,000 from the preregistered table; power from the same S2 datasets; per-label upper-bound acceptance; S3 300 with the exact routing rule; S4 100 and the secondary feature set on 2,000 datasets, reported only; reserved at the worst-case workload | Phase 2, after the pilot |
| 20 | Window and missing-data rules | Δ_w = h_max; causal initial state; τ_j = ½ local median interval (10 intervals); n_k ≥ 10; f_min = 0.8; cells: preregistered bins, chosen **from P only** (or a separate scope-screening set), ≥ 20 scheduled and ≥ 20 valid windows, v_c ≥ 0.8; ≤ 5% unassignable; ≤ 20% sealed exclusions | Phase 5 preregistration |
| 21 | Discrepancy feature sets, per dataset | Primary: the largest `exogenous` set (setpoints, open-loop schedules, model-simulated states and commands); secondary: plus `lagged_measured`. Record the controller law if it is known, since it makes closed-loop simulated features possible | Phase 2 preregistration |
| 22 | Billing kill switch | **Decided and built 25 Dec 2026 (A-090).** Two budgets on the **whole billing account**, both publishing to Pub/Sub topic `billing-budget-alerts`, and the function `billing-stop` (us-central1, source `infra/billing_stop/`): it unlinks billing from **every** project on the account when gross use (before credits) reaches **$250**, or when anything at all is charged after credits (**$0.01**), which catches the credit running out or expiring. A self-test message showed it can stop all three linked projects; below-limit messages were ignored. **Limit:** Google's cost data arrives hours late, so the stop lands after the threshold; the $50 gap below $300 and low quotas are the margin. A project added later must grant `sa-billing-stop` the Project Billing Manager role, or it isn't covered (step 6 checks this) | **Done** |
| 23 | Keeping agents away from your credentials | A separate `strathe-agent` macOS user (recommended, and now also what keeps agents out of the archive drive, §2d); otherwise no human `gcloud` login on the development Mac at all, which leaves the archive export without a safe place to run | **Phase 0** |
| 24 | Discrepancy-test design | **Within-fold tests merged by 2·mean** (the default: keeps every session for fitting); a separate diagnostic role D if the partner data give enough sessions that P stays adequate without them | Phase 2 preregistration |
| 25 | The second copy of the archive | **Decided 22 Dec 2026: one drive only.** The second copy is an encrypted cloud copy in its own project (A-084). **Under A-090 it lasts only as long as the trial credit;** after that the archive is `ONE_COPY` again unless you add a second drive or allow a paid archive. Encrypt the current drive after the cloud copy is verified | **Now**, before the rest of Phase 0 |
| 26 | The licence of the reference dataset (A-079) | **Decided 22 Dec 2026 (A-085): not needed while it is used for testing.** Before anything resting on it leaves the project (a customer, an investor, a paper, or a public repository), you email the Ocean Systems Lab asking for CC BY 4.0 or written permission. With no reply after 30 days, the KTH reference takes over outside the project, once its own licence scope is confirmed (#29) | Before the first outside use |
| 27 | New OOI REMUS downloads | You said no new OOI downloads on 12 Nov, and this list suggests expanding them. Recommendation: **register them, but don't download yet**. Fin-steered vehicles come after the first BlueROV2 Heavy model | Before wave 2 |
| 28 | What partners agree about fitted models if they withdraw their data (class C) | Ask for `keep` for fitted parameters and summary metrics, and accept `delete` for everything else | Before the next partner agreement |
| 29 | Confirming licence scope with NTNU, KTH and Narwhal (A-081) | One short email each. **Not needed for testing (A-085).** NTNU's matters most: *Ariel* is a BlueROV2 Heavy with thruster commands and motion capture | Before the first outside use |
| 30 | Written terms for the data partners already sent (A-082) | **Decided 22 Dec 2026: you may use both partners' data for testing (A-085).** If there is an email or message where they agreed, save it in the private record. Written terms covering outside use come before anything resting on their data is shown outside | Before the first outside use |

---

## 15. Changes by version

### v8.20 → v8.21 (the owner's session's decision under your delegation): amendment A-107
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-107 | The statistician's reading of Google's pages for T0-11Z (31 Dec 2026), with the orchestrator's proposal. **Decided by the owner's session under your open delegation of 29 Dec 2026 (#49), in owner inbox #90 (1 Jan 2027)** | **Two rights that the plan needed and didn't name.** **(a)** An account `sa-watchdog-timer` in each compute project, whose only right is to start the job `strathe-watchdog` there, with the settings that the job has: Google's role `roles/run.invoker` on that one job. The plan had Cloud Scheduler start the watchdog, but no account that may do it. `sa-coordinator-timer` may call one address and nothing else, and a right to start itself is one that `sa-watchdog` doesn't need, so neither of them changes. **(b)** Cloud Run's own service agent of `strathe-studies` may read images in the repository `strathe` in `strathe-ci`, and has no other right there: `roles/artifactregistry.reader` on that one repository. Without it Cloud Run can't deploy the coordinator or the watchdog of `strathe-studies`. **P-0.5** tests both, that each can do this and nothing more. Neither costs anything: the four timers of A-103 stay four. Also corrected: A-106's row and heading here still said that it wasn't decided. Nothing is deployed yet, so nothing is affected | §2c, the identity table, P-0.5 |

### v8.19 → v8.20 (the owner's session's decision under your delegation): amendment A-106
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-106 | The physics-engineer's break hunt on T0-11H (30 Dec 2026), with the orchestrator's proposal. **Decided by the owner's session under your open delegation of 29 Dec 2026 (#49), in owner inbox #70 (30 Dec 2026)** | **The finalization gets the time that its work needs.** It got the time limit of one task, and one task's time in the deadline (A-101), but it reads every committed file again. So a job with many small tasks could be computed and paid for, and then end without a manifest. **(a)** Its own time limit is the job's `max_wall_clock`; its deadline stays the job's. **(b)** Its round in the deadline is the larger of the pilot's runtime per task and its reads times 0.1 s. **(c)** The size counts too: `max_output_bytes` at 50 MB a second is added to the reads. **(d)** 15 minutes are added for the three timers that pass before it can start. 0.1 s and 50 MB a second are our assumptions until the first real job has measured them. E and the formula of W don't change; W grows with `max_wall_clock`. No job has run yet, so nothing is affected | §2c, P-0.4 |

### v8.18 → v8.19 (the owner's session's decision under your delegation): amendment A-105
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-105 | The physics-engineer's finding while writing T0-13A (29 Dec 2026), with the proposal of the physics-engineer and the orchestrator. **Decided by the owner's session under your open delegation of 29 Dec 2026 (#49), in owner inbox #67** | **One more account in each compute project,** `sa-job-storage-ci` and `sa-job-storage-studies`, holds the storage rights that a job's token may need, and nothing else: it can't read the private lists in `job-inputs/`, or read or create under `ledger/` or `results/ci/`, by a condition. The coordinator makes a token of it that lives for less than 15 minutes, and exchanges it for the job's narrow one. The plan made both from the coordinator's own account, which can't work: Google refuses a new token for the account whose short-lived token asks for it. **Only that project's coordinator may make tokens for it,** by a role of our own with one permission. **The coordinators lose** their own rights on the data tiers, except the studies coordinator's on the private lists in `job-inputs/`, and on `checkpoints/`, and each storage right that they keep is named. They can't create under `results/ci/` either, where `build.json` decides whether an image may run. **P-0.5** tests that the coordinator can make such a token and that nobody else can, and that it can make one for no other account; **P-0.12** tests the same through real reads, and when the token ends. No charge is known: Google's page on IAM's quotas names none for accounts or for making tokens (read 29 Dec 2026). No job has run yet, so nothing is affected | §2c, the identity table, P-0.5, P-0.12 |

### v8.17 → v8.18 (your decision of 30 Dec 2026): amendment A-104
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-104 | Your decision of 30 Dec 2026 (owner inbox #60): "Yes, raise to $20", the stop for the T1 builds, after you were told that the money comes from the $300 trial credit and not from your card. By the owner's session under your open delegation (#49): the shared-overhead line that the builds count against goes with it, and the owner's session's hunt on `reservations.py` (#57), points 1 and 2 as the orchestrator chose them, and the orchestrator's notes on `vms/` from T0-12B and on shared overhead from T0-11K. What the daily check takes off, and P-0.11 (h) and (i), come from the review of this text by the orchestrator and the data-engineer | **(a) Late charges:** the attributed job costs of the project-level check are the totals in `ledger/actual/`, so a charge of a job that arrives after its reconciliation is in the remainder, and the check runs at least daily, not weekly. A wait before reconciling would cover only the delay that Google states. The check takes off what the allowance already holds, each job once, and sets one amount anew. Otherwise a running job would count beside its W, and an old remainder again every day. **(b) A resource that nothing accounts for** goes on costing during a new job's life: each reservation keeps back its rate until the new job's deadline plus L_watch, and gives it back when it is closed. What was spent is charged as before. Refusing instead would stop all work for a disk of a few cents. **(c) The T1 builds** stop at $20, not $10, and count against a shared-overhead line of $25, not $15, inside the same $250 allowance. The kill switch and A-090 are unchanged. **(d) `sa-watchdog`** also keeps a list under `vms/` of the VMs it has seen of each job, so that one that Batch's records lack still counts (T0-12B). **(e) Shared overhead** also pays, in a job's storage requests, the pages of a listing that holds other jobs' objects and requests repeated after an error: no single job causes the first, and no definition bounds the second (the platform-engineer's question on T0-11K). No job has run yet, so nothing is affected | §2c, §14 (#17), P-0.11, the identity table |

### v8.16 → v8.17 (your decision of 27 Dec 2026): amendment A-103
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-103 | Your two yeses of 27 Dec 2026 to the orchestrator's proposals: (a) to (e) and the question about `sa-build` in owner inbox #44, (f) to (m) with your limits in #45. (a) to (c) come from the statistician's work on T0-31, (d) from the physics-engineer's break hunt on `cloud_batch_runner.py`, (e) and (f) from the data-engineer's work on A-102 and A-103, (g) to (m) from the platform-engineer's reading for T0-11H. **What #45 didn't cover was approved later:** in owner inbox #47 (29 Dec 2026), the four timers and their $0.10 a month in (j), where #45 says two and $0; in (h), that the job's ID and the log files' names are checked by our code, where #45 asks for a condition; and two log files, the job's and its finalization's, where #45 says one. By the owner's session under the owner's open delegation of 29 Dec 2026 (#49): the file with the facts for the finalization, an attempt's unknown ending, and (#53) the orchestrator's proposal (n) and the physics-engineer's that the log of a job without a finalization is exported too, and (#56) their last readings: the log limit divided among the attempts with a part for Batch's agent, which job (n) means, the MD5 before the SHA-256, the reservation held until the finalization's log is exported, the tier by the bucket and the partner by the definition's codes, and the archive's copy metered from the listing | **(a) What a job's account may do besides asking for tokens:** report its state to Batch (`batch.states.report`), write log entries (`logging.logEntries.create`) and read images from the registry `strathe`, those of `strathe-studies` too. Without these no job runs. It still holds no storage right. **(b) Checkpoints in CI:** `strathe-ci` gets its own bucket, `strathe-checkpoints-ci`, with the same deletion after 30 days, because the only one was in `strathe-studies` and may hold what was made from partner data. **(c) The heartbeat** is also written to Firestore, and the coordinator reads it there. It may read no metrics, so it couldn't have refused on a stale heartbeat. No new right. **(d) The image must be one that T1 passed:** the runner and the coordinator also ask for a `build.json` of the commit that has `t1_exit` 0 and names the image's digest. The label and the green check alone would also let an image of a failed build run. The coordinators' row in the table of accounts names this purpose, for (k) too. It is no new right: they can already read `results/`. **(e) The actual cost** also counts the archive's cloud copy, with the terms of A-102 (e), from the listing of the job's folder, its bytes and objects, with a manifest or without one. Otherwise money that is spent would return to the allowance. **(f) Studies:** only the coordinator's checks count, and the runner there sends the build's ID and nothing else. `sa-studies-submit` could read neither the label nor `build.json`, so the runner would have refused every study. **(g) The registry:** `sa-ci-submit` and the coordinators may read the one repository `strathe`, for the image's label. **(h) The job's logs:** the coordinators may read Batch's two logs, through one log view, and export into the folder of the job they finalize at most two files, the job's log and its finalization's (a Batch job of its own), each with the entries of that one Batch job only. Nobody could make these files. The manifest needs the job's log; the finalization's log can't be in the manifest that it writes, so the archive's receipt names it and the actual cost counts it, and the reservation isn't closed until it is exported or recorded as impossible. A job that ended without a finalization has its log exported too, before its `NO_MANIFEST.json`, because that log explains the failure. The limits keep back each file that A-103 names: its object, its request and an upper bound on its bytes. The log limit holds for what is written: a fixed part of `max_log_bytes` is kept back for the finalization and one for Batch's agent, the rest is divided among the attempts, and each attempt's wrapper cuts at its share; the export stops at the limit, and a file that was cut says so. **(n) A job that ended without a result,** with `NO_MANIFEST.json` and no `manifest.json`, is exported to the archive too, as it is, as soon as its `NO_MANIFEST.json` is written, under the state `ENDED_WITHOUT_RESULT`, never citable: its files proven by the SHA-256 of what the export read, after an MD5 equal to the bucket's; the tier by its bucket, the partner by the codes on its definition. A job with both files is exported as a finalised one and stays not citable. **(i) Batch's record of each task:** the coordinators may read it (`batch.tasks.get`, `batch.tasks.list`). **(j) A timer** in each compute project calls the coordinator every 5 minutes, with an account that can do nothing else, `sa-coordinator-timer`. Without it, nobody would start a finalization or settle a cost. With the watchdog's two there are four timers, for $0.10 a month. **(k) A study's file and image:** `jobs/<job_id>.yaml` at the tag, and the image that the commit's green `build.json` files name; none or two different ones are refused. **(l) The approver's address** is set at the deployment and is in no file in Git; without it every study is refused. **(m) The heartbeat** is stale after 15 minutes, by Firestore's server time; a missing one and one from the future are stale too. **An attempt's ending may be unknown** in the manifest, and the manifest says which endings come from Batch. **The table of accounts:** `strathe-studies` has no `sa-build` until something there builds an image, and `sa-coordinator-timer` is new. No job has run yet, so nothing is affected | §2c, §2d, P-0.3, P-0.13, P-0.14 |

### v8.15 → v8.16 (your decision of 27 Dec 2026): amendment A-102
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-102 | Your two yeses of 27 Dec 2026 to the orchestrator's proposals: (a) to (d) in owner inbox #38, (e) in #40. (a) and (b) come from the physics-engineer's break hunt on the watchdog, (c) from the platform-engineer's note, (d) from the review of A-101's record for every job, (e) from the physics-engineer's break hunt on `cost.py` | **(a) The ceiling:** the coordinator also refuses a `max_cost_usd_hard` that isn't above N_vm × `max_wall_clock` × (machine + disks) × (1 + `vm_overhead`), and says how high it must be. This check doesn't change W. The watchdog's accrued cost holds the overhead and W doesn't, so a ceiling equal to W could stop a healthy long job. The example of what the accrued-cost check catches changes with it: a boot loop within N_vm VMs now meets the deadline first. **(b) P-0.10:** the watchdog of `strathe-ci` gets one setting that names one test job and a lower ceiling for it. It can only cancel earlier, and is refused for `strathe-studies`. **(c)** The coordinators' accounts also read `cancellations/`. **(d) A job cancelled after its manifest was written** also gets `NO_MANIFEST.json`, before its reservation is closed, so that its folder doesn't look citable. That is one more object, with its bytes, and the limits keep both back; its requests were kept back already. **(e) W also counts the archive's cloud copy:** the archive's second download, one retrieval, and the copy's requests and storage for Google's 365-day minimum. The quarterly sample goes to the shared overhead. For 10 GiB of results that is about $1.85 and the requests. No job has run yet, so nothing is affected | §2c, P-0.4, P-0.10 |

### v8.14 → v8.15 (your decisions of 26 and 27 Dec 2026): amendment A-101
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-101 | Your decisions. Points 1 and 2: 26 Dec 2026 (owner inbox #17 and #16). Points 3 to 6, the public hash in point 1 with its limit, four of the data-engineer's choices, and a record for every job: 27 Dec 2026 (owner inbox #35). **#35 doesn't mention these, so your yes to merging has to cover them:** point 7 (a study is requested by a tag, and an approval counts once and for one job); four corrections from the platform-engineer's independent run (who starts the finalization and when, how a person gives the price of a resource without one, when the slot is released, where the cost of an unregistered job is counted); and the name and outcomes of `NO_MANIFEST.json`. The gaps were found in the reviews and logs of T0-10A, T0-11A, T0-11D, T0-11E and T0-12A | **1. Partner data:** a job definition in Git names a partner dataset by its registry code only. The addresses and hashes are in a private list per job, which your side writes in `strathe-studies`; the studies coordinator merges it and keeps the full definition and manifest in the restricted bucket. A partner's deletion request finds and deletes both, by the codes in their metadata. The public ledger may give one hash for such a job, that of its whole manifest, and only for a claim that the partner has agreed to publish. **2. Actual cost** goes into the create-only `ledger/actual/<job_id>.json`; the manifest may say `null`. The billing export is read-only to the coordinators, free at the expected size, and turned on before the first job. **3. A reservation keeps** the definition's SHA-256, machine, disks, `vm_overhead`, `max_cost_usd_hard` and the leased runner account, so a changed definition is refused. **4. A forgotten resource** is recorded by the watchdog and charged by the coordinator before its next reservation, each hour once; one without a price stops new reservations until a reviewed change gives it. **5. `sa-watchdog` also writes** `cancellations/`, `incidents/`, reservations and the budget document, and the plan says which part of that limit is code and not a permission. **6. The finalization** runs in a second Batch job of the same reservation, after the watchdog has recorded that the first one's VMs and disks are gone, and until the same deadline, so W already covers it; the planned duration counts one more round, and E one more task. A job that ends without a manifest gets the record `NO_MANIFEST.json` instead, and is never citable. **7. A study is requested by pushing a tag, never by invoking the trigger,** because Google's one permission for that also allows editing the trigger and switching its approval off. No agent can hold it in `strathe-studies`, and the build's steps are stored in the trigger. The coordinator looks up the build itself, so your approval counts once, and only for the job in the commit you approved. No job has run yet, and no trigger exists, so nothing is affected | §2c, §2d, P-0.4, P-0.9, P-0.15 |

### v8.13 → v8.14 (your decision of 27 Dec 2026): amendment A-100
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-100 | Your approval of 27 Dec 2026 of the orchestrator's two proposals. The statistician found both gaps while writing T0-11D: §6C doesn't say how a job seed and a task index fill its key, how the key is encoded, which bits of the hash are used, or how a task gets one whole number from it; and §2c's token couldn't read the job's own results, which a retry after the commit and the finalization must do | **1. The seed rule `philox-6c` is exact:** the fields (job seed, task index, `"task_seed"`, 0, 0, 0, 0) as a JSON array without spaces, the first 16 bytes of its SHA-256 as the big-endian key of NumPy's Philox, and the first `random_raw()` value as the task seed. Two test values are given; the orchestrator and the statistician computed them separately. **2. A task's token may also read and list its own job's `results/<job_id>/`,** and list its own checkpoints and its declared input folders. It still reaches nothing of another job, and can't overwrite or delete. The coordinators' accounts may therefore read and list `results/` and `checkpoints/`, because a token can't allow more than the account that issues it. P-0.12 now also tries to list another job's files. No job has run yet, so no result is affected | §2c, Phase 0 (P-0.12) |

### v8.12 → v8.13 (your decisions of 26 Dec 2026): amendments A-098 and A-099
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-098 | Owner inbox #13 and #14 of 26 Dec 2026. Enabling Cloud Build in `strathe-ci` gave its older account, `{number}@cloudbuild.gserviceaccount.com`, Google's role `roles/cloudbuild.builds.builder`, which can change and delete stored objects and upload images. §2c didn't list the account, but every triggered build needs it: Google's triggers use it to create the build, even when the build runs as `sa-build` | **The older Cloud Build account is in §2c's table, with our own role `stratheBuildStarter` in place of Google's.** The role has one permission, `cloudbuild.builds.create`, the one that Google says the account must keep. `apply.py` creates and grants it, reads both back, and only then removes `roles/cloudbuild.builds.builder`. `check.py` fails if the role allows anything else, if another member holds it, or if Google's role is back. **This goes against a warning from Google:** "Don't remove the IAM roles from the legacy Cloud Build service account". The reason is this plan's least privilege, and Google's own advice to replace the role with one that has fewer permissions, where possible. If one permission isn't enough, the first real triggered build fails with a permission error and nothing starts. Then only the permission named in that error is added, after a review; `builds.builder` never comes back | §2c, `infra/projects/` |
| A-099 | Two wrong paths in §2c, found by the statistician in T0-29 and confirmed by the orchestrator on 26 Dec 2026. Everywhere else, the plan puts job files under `results/<job_id>/` and the ledger's files under `ledger/`, inside the results bucket | **Two paths are corrected; no rule changes.** Ledger entries cite `gs://strathe-results/results/<job_id>/manifest.json`; the folder `results/` was missing. `sa-archive-open` creates its receipts under `ledger/archive/` in `strathe-results`, beside `ledger/spend/`, not under `results/ledger/archive/`: with its permission on that folder, every export would have stopped at its receipt. All other storage paths in the plan were looked through, and none has the same slip | §2c |

### v8.11 → v8.12 (your decisions of 26 Dec 2026): amendment A-097
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-097 | Owner inbox #7, answers 2 and 3, of 26 Dec 2026. §2a ran T1 on every pushed PR head, which spends the trial credit on heads that can't be merged yet; nothing tracked what the builds cost against decision #17's $15; and a second build of one commit would have written to the first one's report folder, whose objects can't be replaced | **`strathe-t1` is built only when the owner's session asks for it,** by commenting `/gcbrun` on the PR, on a head whose review has no open finding, whose independent run has passed and is logged, and whose GitHub check `test` has passed. Agents never write `/gcbrun` in a pull request, not even as an example. All agents share one GitHub login, so this is a procedure, not a technical limit; a breach is logged at once. **Each build's cost goes into a running total in the proof ledger,** against the $15 for shared overhead (#17). The owner's session gives each figure from `build.json`. At $10 no further build is started and the owner's session is told. No build is free: Google's free build minutes are for another machine type. **Each build has its own report folder,** `results/ci/<sha>/<build id>/` | §2a, §2c, §14 #17, `CLAUDE.md`, `proofs/LEDGER.md` |

### v8.10 → v8.11 (your decision of 26 Dec 2026): amendment A-096
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-096 | You decided both questions from T0-15A's log on 26 Dec 2026. §2d put a deleted file's hashes in `data_registry/deletions/`, which is in Git and public, while A-082 and A-093 keep partner hashes out of Git; and it didn't say what happens to the partner's entries in `MANIFEST.sha256` | **The full deletion record is private.** The tombstone (object hashes, jobs, places) is kept on your private restricted volume, never in Git. The file in Git, `data_registry/deletions/<request_id>.yaml`, keeps only the request ID, the status, the dates, the affected claims, and whether a private record exists. If the agreement forbids keeping hashes, no private record is kept. The export, the monthly check and a restore stop if the Git file names a private record that is missing or unreadable, because going on could bring deleted data back. **The partner's entries leave `MANIFEST.sha256`,** and every copy of it, on the drive and in the cloud copy; everyone else's entries stay unchanged. P-0.15 tests both | §2d, P-0.15, A-072, T0-14A, T0-15A |

### v8.9 → v8.10 (your decisions of 26 Dec 2026): amendments A-094 and A-095
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-094 | "Approve A-094", on the orchestrator's terms. The plan contradicted itself: §2d lets only `sa-archive-open` and `sa-archive-restricted` write to `strathe-store`, but Phase 0 makes the first cloud copy before those accounts exist | **The first copy only** is made with your own login (`gcloud auth application-default login`), using only `scripts/archive/archive_copy.py` (T0-01), and the login is revoked straight afterwards (`gcloud auth application-default revoke`). Nothing else is written to `strathe-store` with your login. Once the two accounts exist, the whole first copy is checked again through them: each object read back by the account that will own it and compared with the manifest on the Mac, where restricted objects are decrypted with your keys, since `sa-archive-restricted` can't decrypt. Reading everything back costs about as much as the uploads, plus retrieval and download per GB, so it is priced before it runs (A-076) | §2d, Phase 0 (step 1), §11, T0-01 |
| A-095 | "Option 1": what you already have is enough for the first copy; you confirmed that both written agreements cover an encrypted copy in Google Cloud. §2d lets partner data into the archive only once its data-rights record says `archive_copies: allowed`, and A-060 (with A-067 and A-072) forbids any partner upload before P-0.12; the records come with T0-04 and P-0.12 with T0-13, both after the first copy | The first copy (T0-01) includes both partners' data, **encrypted on the Mac with that partner's own key**, before their records exist and before P-0.12. The permission is A-085 (internal testing on both partners' data, in the cloud too) and A-093 (both partners agreed to be named). This copy differs from the uploads A-060 guards: it goes to `strathe-store`, not `strathe-data-partner`; it is encrypted on the Mac with each partner's own key, which never reaches the cloud; and no agent, job or runner has any role in `strathe-store`, so the access paths P-0.12 tests don't reach it. A-060, A-067 and A-072 stand for every other partner upload. When T0-04 writes each partner's record, it says `archive_copies: allowed` only if that partner's written agreement covers archive copies, citing the agreement's date and SHA-256, and counts this copy. If the agreement doesn't cover them, or the partner later refuses, its key is destroyed (§2d), which makes its cloud copy unreadable. Nothing else changes: raw partner data stay out of Git (A-082), and new partner-derived results still leave the project only with that partner's agreement (A-085) | §2c, §2d, Phase 0 (step 1 and the note after the steps), §11, T0-01, T0-04 |

### v8.8 → v8.9 (your decision of 26 Dec 2026): amendment A-093
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-093 | You made the repository public on 26 Dec 2026 and said it stays public: "Yes, partners agreed" | Both partners agreed to be named, and to the partner-derived results already in tracked files being public. Partner and vehicle names and those results may stay in the repository, and T0-18 (the name scrub) is dropped. **Unchanged:** raw partner data, session lists, file names, counts and hashes stay out of Git (A-082) and are encrypted in the archive (A-084); registry records keep the codes `partner_a` and `partner_b`; a new result resting on partner data still leaves the project only with that partner's agreement for it (A-085). The partners' written agreement is kept in the private record | §2e, §11, A-082, A-085, T0-18 |

### v8.7 → v8.8 (your decisions of 26 Dec 2026): amendments A-091 and A-092
| Amendment | Prompted by | Change | Where |
|---|---|---|---|
| A-091 | Building step 6 (T0-07): §2c moved the working buckets to `strathe-store` so a kill switch on the compute projects couldn't touch stored results, but the switch built under A-090 stops **every** project, `strathe-store` included; and §2d lets only the archive accounts write in `strathe-store` | The working buckets stay in the compute projects: the open ones in `strathe-ci`, the restricted ones and the checkpoints in `strathe-studies`. `strathe-store` holds only the archive. A working bucket never counts as an archive copy; a result is protected only once it is on the drive and in the `strathe-store` archive | §0, §2c, §2d, Phase 0 |
| A-092 | The orchestrator's review of T0-05: `nearest_rank(range(1, 21), 1 - 0.95)` returned the 2nd value, not the 1st, because q·n was computed in floating point; 1,263 of 610,610 three-decimal cases were wrong, and an int of 10⁴⁰⁰ raised `OverflowError` | The rank is computed in exact rational arithmetic. A float q is taken as the nearest three-decimal level when within 10⁻¹² of one, otherwise refused; ints and `Fraction`s are exact. All 614,614 cases checked give the hand rank, for n up to 10⁷ | §0, Phase 0 (P-0.2), Appendix A |

### v8.6 → v8.7 (your decision of 25 Dec 2026): amendment A-090
| Amendment | Your words | Change | Where |
|---|---|---|---|
| A-090 | "Never go over the 300 dollar limit of the free trial. Only use the free trial credits under no circumstances" | No paid spending: the kill switch (#22) is built on the whole billing account (gross stop at $250, net stop at $0.01); decisions #9, #17 and #22 taken at their defaults; large studies sized to the remaining credit; the cloud copy of the archive is temporary | §0, §2c, §2d, Phase 0 step 1, §14 #9, #17, #22, #25 |

### v8.5 → v8.6 (two independent reviews; fixes only): amendments A-086 to A-089
An earlier v8.6 draft (the PC as an official runner, the $300 trial only) was withdrawn on 22 Dec 2026, before it was adopted. Its amendment numbers are reused here.

| Amendment | Review finding | Change | Where |
|---|---|---|---|
| A-086 | Three tests sized per claim but judged all together, so a correct method would usually fail | P-2.6 sized for the whole family (560 / 504 / 459); P-2.14 at 600 datasets; P-5.3 sized with n_C, α, n_S and p_req together; the bundle's coverage field reworded; VALIDATED described as an intersection-union test | 2d, P-2.14, 5e, §14 #3, #15, Appendix A |
| A-087 | The lint fails on day one; HoloOcean can't be in the image; the Free Trial's limits; small text errors | Baseline-mode lint; HoloOcean as development evidence; large T2 studies wait for the paid account; the audit stored with its hash; the F-06 line reference; merge enforcement described as not adopted | §0, §2c, Phase 0, Phase 4 |
| A-088 | The password manager is a single point of failure for both copies | Its recovery kit kept off-site | §2d |
| A-089 | Fresh data and the fit gate | The plan states that Phase 5 needs at least 29 new sessions, that none exist, and that `FIT_CONDITIONAL` is the likely first rating | 5a |

**Considered and not adopted.** The assumptions review also recommended changes of scope or decision. They remain open, and can be adopted later by amendment:
- cutting the plan to a 10-step minimum and deferring the coordinator, deletion rehearsal, external-data waves and fleet work;
- sending the partner and licence emails now, because the new sessions they would ask for are the slowest dependency;
- making the discrepancy test a reported diagnostic rather than a fit gate for the first vehicle;
- putting a calendar date on the feature freeze.

### v8.4 → v8.5 (your decisions of 22 Dec 2026): amendments A-084 and A-085
| Amendment | Your decision | Change | Where |
|---|---|---|---|
| A-084 | "This is the only drive I have, so make that work" | The second copy is an encrypted copy in Google Cloud Storage, in a separate project no job can touch, with per-partner keys kept off the cloud; a small third copy on the Mac; the account upgraded to paid before the trial ends | §2c, §2d, P-0.15, Phase 0, §14 #25 |
| A-085 | "It is not commercial use, it is just testing", and you may use both partners' data | Internal testing on the reference and partner data goes ahead now, in the cloud too. Emails and written terms move to before the first outside use. Results still can't leave the project until then | §2c, §2e, 5a, §11, §14 #26, #29, #30 |

**What these don't change:**
- **What counts as outside use:** a customer, an investor, a paper, marketing, or the repository being public. Strathe's eventual purpose is commercial, so the block on outside use stays exactly as A-079 says.
- **Licences that forbid commercial use** (CC BY-NC, such as Bremen and SeaClear) stay excluded. A company testing its own product is likely to count as commercial use under them, so they need the owner's permission even for testing.
- **The checks on rights** stay automatic (P-0.16): nothing has to be remembered by hand.

### v8.3 → v8.4 (fourteenth review, freeze edition): amendments A-079 to A-083
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-079 | The reference dataset has no licence | An explicit blocker on outside use that follows everything derived; the list of what rests on it; a deadline; a replacement already running as a second baseline | §2e, P-0.16, Phase 0, 5a, Phase 7, §14 #26 |
| A-080 | P-5.6 said vehicles but listed sources | V counts unique `vehicle_id`s; configurations nest inside a vehicle; designs counted separately; unclear identity is counted both ways and the lower bound reported | §2e, P-1.12, P-5.6 |
| A-081 | NTNU's licence may cover only software | `licence_scope` in gate G2; NTNU, KTH and Narwhal pending until their owners confirm | §2e, P-1.9, §14 #29 |
| A-082 | The partner's flight logs weren't in the registry | A record for every dataset already held, with partner details kept private | §2e, P-1.9, §14 #30 |
| A-083 | Source counts aren't strength of generality | Fixed wording, banned counts, and a check | §2e, Phase 7, P-7.1 |

**Where v8.4 goes beyond the fourteenth review:**
- **The licence problem reaches the fleet work.** The fleet's "true vehicle" is the reference calibration, so every fleet result and trained policy inherits the missing licence. A blocker on the dataset alone would have missed them.
- **The replacement is run, not only planned.** Asking whether the reference *could* be replaced is best answered by a second baseline from the same frozen procedure.
- ***Ariel* is built on a BlueROV2 Heavy.** The review calls it a different vehicle. It is, but it is the same design family, so it adds a vehicle and not a design. It is also more useful than v8.3 said: six runs have motion capture, which is independent truth.
- **Counting configurations would inflate V too.** The review suggests listing vehicle/configuration IDs. They are listed, but one vehicle in two configurations still counts once, and must pass in both.
- **The partner's flight logs can't be fresh evidence.** They belong in the registry, but every campaign has already been used.
- **Partner details stay out of Git.** The registry is tracked and the repository has been public, so the review's request for a full record is met in the private part.

### v8.2 → v8.3 (thirteenth review and your data sources): amendments A-071 to A-078
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-071 | The archive account couldn't read what the archive promised to keep | Separate open and restricted archive accounts, with exact permissions; ciphertext yes, key never; reads logged; restricted results in their own bucket | §2c, §2d, P-0.14 |
| A-072 | Deletion requests conflicted with retention | Four classes of data; no retention or lock on any bucket that may hold partner data; the full deletion order across cloud and both drives; tombstones; what happens to claims | §2c, §2d, P-0.15, §14 #28 |
| A-073 | The prior's 95% region is an assumption | Stated as a condition; a prior-conflict check; a sensitivity report; a test with a wrong prior | 2c, P-2.14 |
| A-074 | Marginal and simultaneous coverage not distinguished | One simultaneous bound over all channels, another over all channels and cells; joint coverage is what P-2.14 tests; marginal figures labelled | 2c, P-2.14 |
| A-075 | The 99% level read as a guarantee | Nominal, demonstrated and real-vehicle statements kept apart, in four bundle fields | 2c, bundle |
| A-076 | Refresh prices before each deployment | A 30-day age limit enforced by the coordinator, and a refresh before every large study | §2c, P-0.4 |
| A-077 | **Your request:** widen the data | The registry, seven gates, use classes, sealing before looking, the ranked list, and the multi-vehicle study | §2e, P-1.9 to P-1.11, P-5.6 |
| A-078 | "Freeze the specification and start implementation" | The ordered Phase 0 work list | Phase 0 |

**Where v8.3 goes beyond the thirteenth review and your list:**
- **The "three standard deviations" test never left the prior's region.** The review took it as evidence about a wrong prior. With six parameters, the 95% region reaches 3.55 standard deviations, so the truth was still inside. The new case is placed by the region's own radius.
- **Simultaneous coverage could be had almost for free.** The review offered a choice between labelling results marginal and correcting for multiplicity. Bounding the largest scaled error gives a joint statement for about 10% more width in the example.
- **The archive would have undone deletions.** The monthly repair restores missing files from the other copy, and the export copies whatever the cloud holds. Both now obey tombstones.
- **Deleting files doesn't reliably erase them from a drive.** One encrypted volume per partner makes erasure a matter of destroying a key.
- **Withdrawn data must withdraw claims.** A result that can't be re-run can't stay in the ledger as reproducible.
- **Four of the 25 sources were already used,** including the one listed second as a possible new find. Counting them as fresh evidence would have overstated the result.
- **The reference dataset has no licence in its repository.** That is a bigger risk to a commercial product than anything else on the list, and an email may fix it.
- **More vehicles, not more gigabytes, is what shows generality.** Eighteen sources sounds like a lot, but five passing vehicles show only a 55% pass rate.

### v8.1 → v8.2 (twelfth review and your archive request): amendments A-064 to A-070
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-064 | P-2.14 claimed 95% coverage but accepted 90% | The review's option B: nominal 99%, demonstrated minimum 95% (lower bound ≥ 0.95; 484 of 500), sized for power 0.974 at a true 0.98 | 2c, P-2.14 |
| A-065 | The estimated bias had no upper bound | The bound now covers the actual squared parameter error in the dataset, variance and bias together, plus a worst-case term for the prior; per-cell limits over the scope | 2c, P-2.14, §14 #16 |
| A-066 | A nonsignificant diagnostic isn't evidence; uncorrelated isn't independent | Screens and equivalence tests separated; E1–E3 with margins justified by P-2.15; the exact label needs one segment per session | 2c, P-2.12, P-2.15 |
| A-067 | No test that one job can't read another's token | A runner account leased to one job at a time; tokens handed over directly, never stored; outputs isolated too; the cross-job tests | §2c, P-0.12 |
| A-068 | Disks, requests and log retention not fully priced | New disks only; orphan sweep; object and request limits; 30-day log retention; no hidden checkpoint versions; clean-up failures can't be silent | §2c, P-0.13 |
| A-069 | **Your request:** export all the data to the external drive | The archive: verified export of everything, a second copy, encrypted volumes, monthly check, quarterly restore test, an export deadline before the trial ends | §2d, P-0.14, §14 #25 |
| A-070 | "Do not let the cloud infrastructure become the project" | The platform's scope is frozen after P-0.14; Phase 1 and the T1 fixes don't wait for it | Phase 0, §11 |

**Where v8.2 goes beyond the twelfth review:**
- **The average error was the wrong thing to bound.** The review asked for an upper bound on the bias. But variance plus bias² is what the error is *on average*, and a flag is raised on one dataset. In the simulated example, v8.1's bound covered the actual error 43–62% of the time, against 96–99% for the new bootstrap bound and at least 99% once the prior term is added.
- **The prior's pull is invisible to a bootstrap.** With an informative prior and the truth three prior standard deviations away, the bootstrap bound alone fell to 96%. The separate prior term restores it.
- **Outputs needed isolating, not only inputs.** Under v8.1, one job could have written files into another job's results.
- **A leaked bearer token would work until it expires.** The review asked for a test that using another job's token fails. That can't be promised, because these tokens aren't tied to an identity. The plan makes them unobtainable and short-lived, and says so.
- **Deleted checkpoints would have been billed forever.** With versioning on, the 30-day clean-up would only have hidden them.
- **The archive drive would have bypassed the data-access rules.** macOS ignores file ownership on it, so an agent account could have read every partner recording there, however well the cloud was locked down.
- **A single drive would only have moved the risk.** Two verified copies are what make "never lose it" realistic.

### v8 → v8.1 (eleventh review): amendments A-058 to A-063
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-058 | Rotating a session's segments independently needs joint invariance; H_ctrl defined but not used for logged commands | Condition A_CI-joint, conditional on session constants; exact in the VAR branch, a guard band and an `approximate` label in the state-space branch, or one segment per session; junction diagnostic; full transitive dependency M(f, s) of logged commands from the controller's input timestamps, with rejection when it can't be reconstructed | 2c, P-2.13 |
| A-059 | Bootstrap bound underspecified; variance isn't bias; three sensors can't test correlation; a flat spectrum doesn't show white noise | Bootstrap specified with its Monte Carlo upper bound; the bound's own coverage tested; bias estimated and added to ρ_c, or `NOT_ASSESSED` at bounds and weak directions; ρ_max cap; `redundant_hover` needs ≥ 4 sensors, a test for uneven correlation and an allowance for shared noise; Allan-variance low-frequency terms for `spectral_hover` | 2c, P-2.14, §14 #16 |
| A-060 | The agent could read datasets through `sa-ci-submit` | Submitters have no data access; data tiers; per-job downscoped input tokens; P-0.12 before any partner upload | §2c, 5a, Phase 0 |
| A-061 | A lost create response released a live job's reservation | Deterministic job name, idempotent creation, reconcile by name before release, two confirmed absences, fail closed; fault-injection tests | §2c, P-0.11 |
| A-062 | VM packing assumed; label-only reconciliation; the outage reserve depended on a person | One task per VM and N_vm = min(tasks, parallelism), checked against Batch; resource allowlist; per-service attribution and a project-level check; in-task deadline guard; heartbeat gate; r_max on whole-machine prices; automatic and human protections separated; P-0.13 | §2c, §12, §14 #17 #22 |
| A-063 | Tolerances read as a demonstrated 5% | Nominal level and acceptance tolerance kept apart in P-2.12, the gate and the bundle | 2c, 2e |

**Where v8.1 goes beyond the eleventh review:**
- **Joint invariance is met, not just assumed, in the main branch.** With a correct VAR(p), dropping each segment's first p samples makes every tested innovation the true one, independent of earlier segments however short the gap. Shared offsets are constant under rotation. That keeps the exact label where it is actually earned.
- **The noise must not get louder in some maneuvers.** Exchangeability fails if the variance, not only the mean, depends on the features. A squared-innovation regression now checks that.
- **For pointwise admissibility, the danger is the latest measurement, not the oldest.** An integrator's unbounded memory reaches backwards, away from the residual being tested. What must be right is s_last, the newest measurement the command used, which is why the controller's input timestamps matter. The unbounded memory does matter under rotation, and that is what the `approximate` label covers.
- **The deadline now enforces itself.** Each task stops itself at the deadline, and the coordinator stops accepting jobs when the watchdog goes quiet. So the only exposure left to a person is a double failure.
- **An honest worst case for not responding.** At a 32-vCPU quota, a double failure costs about $39 if answered in a day, but about $545 over Batch's 14-day limit. That is what makes the kill switch worth having on a paid account.
- **Agent-launched jobs are bounded too.** An agent could submit a job that reads data and writes it somewhere it can see. The CI coordinator can only mint tokens for the open tier, so partner data can't leave that way.
- **Even four sensors can't see noise they all share.** It cancels in every difference, so the four-sensor test catches uneven correlation only. The plan says so, raises the floor to allow for it, and prefers an independent motion reference.
- **Two recordings, each where it is clean.** Hover measures high-frequency noise, where motion is negligible. A bench recording measures low-frequency drift, where there is no motion.

### v7.2 → v8 (tenth review): amendments A-051 to A-057
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-051 | Pooled cross-fit residuals weren't jointly exchangeable; ℓ_dep undefined | Tests within each fold, exact conditionally on the training folds; 2·mean merge, valid under any dependence; B_max 2,000 so Holm stays reachable; parameter error handled through ρ_c; an optional diagnostic-session design; dependence horizons τ_η, H_est (finite by restart), H_ctrl, D(t) and E(s₀) defined, with the admissibility rule min D(t) > s₀ + τ_η | 2c, P-2.13, §14 #16 #24 |
| A-052 | The scope was chosen using C, the calibration set | In-scope cells from P alone (or a separate screening set), frozen before any calibration score; C's missingness reported as scope warnings only | 5e, P-5.5, §14 #20 |
| A-053 | The approximate-label rule pointed the wrong way | Every label must pass an upper-bound rule (U(N_ℓ) from the size table) and a power rule; too few datasets means the label can't pass | 2c, P-2.12 |
| A-054 | A 9% inflation isn't a bound; hover floors contain real motion | V_param from fold-specific prediction covariance at each operating point, or a bootstrap of the whole cross-fitting; no fixed factor; floor sources `reference_hover`, `redundant_hover` (three-cornered hat), `spectral_hover`; plain hover dropped; P-2.14 | 2c, 2e |
| A-055 | The allowance check had a race; W wasn't a complete dollar bound | A single coordinator is the only job creator; atomic Firestore reservations of cost and slots, with leases and release; W from VM lifetime, disks, accelerators, logging, storage and network; L_watch measured; spend-rate bound from quotas and a contingency reserve; P-0.11 | §2c, Phase 0, §12 |
| A-056 | Trial credit isn't monthly; trigger editing; build toolchain | Trial-lifetime allowance on the Free Trial; the agent holds neither Cloud Build Editor nor Approver, tested in P-0.9; `toolchain.lock` pins step images, BuildKit, frontend and uv, with an unpinned-image lint | §2c, §14 #17 |
| A-057 | Workload assumed the exact-null expectation everywhere | Expected and worst case separated; VARMA cases and secondary-feature tests budgeted at the worst case; planning ≈ 373 million and worst ≈ 504 million refits | 2e, Appendix A |

**Where v8 goes beyond the tenth review:**
- **Out-of-sample residuals are predictable even with correct physics,** because the fitted parameters are wrong by a little. With enough data, a test of independence would flag that parameter error. The effect-size condition therefore adds ρ_c, the share of variance parameter uncertainty explains, so A-051 and A-054 work as one fix.
- **The merge is chosen for its validity, then the shuffle count is chosen so Holm can still be reached.** With five fold p-values merged by 2·mean and twelve hypotheses, 1,000 shuffles would have made the strictest Holm step almost unreachable.
- **Finite memory by restart, not by decay.** Restarting the estimator from a fixed prior at s − H_est makes the dependence horizon exact; an exponentially forgetting filter is never truly finite.
- **Labels must show power as well as control.** A label that never flags passes any false-flag test, so `PASS` requires both.
- **Nobody, human or agent, creates Batch jobs directly.** With the coordinator as the only job creator, every check is server-side, and the watchdog's "unregistered job" rule becomes defence in depth.
- **The quota is what bounds the worst day.** It caps the spend rate unconditionally, which turns "the watchdog might fail" into a number: r_max × the time to answer the alert.
- **No external IPs means no egress bill,** by construction rather than by estimate.
- **The three-cornered hat removes true motion without any reference instrument,** using three ordinary sensors.
- **Calibration data can still warn without choosing.** C's missingness is reported as a scope warning, so the information isn't lost, but it never changes the scope or q.
- **Each ridge permutation is one product,** because only the residuals move. That is why even the worst case stays affordable.

### v7.1 → v7.2 (ninth review): amendments A-045 to A-050
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-045 | The shift test was not an exact randomization test; mechanical dependence from measured features | Cross-fitted residuals (K = 5 by session); standardized innovations as the tested series; feature classes `exogenous`, `lagged_measured`, forbidden; the complete cyclic group including the identity; assumption A_CI stated, with diagnostics that support but don't prove it; validity labels `exact_under_A_CI` / `approximate` / `not_assessed`; one Holm family over both checks; P-2.13 | 2c, 2e, §14 #16 #21 |
| A-046 | Coverage denominator; causal initial state; irregular tolerance; deterministic scope reduction | Guarantee stated on valid, in-scope windows of eligible sessions, with valid fractions and the 0.9·f_k floor reported; forward-only initial state; τ_j = ½ local per-channel median interval, evaluation at the actual sample time; preregistered envelope cells with a fixed in-scope rule; P-5.5 | 5e, §14 #13 #20 |
| A-047 | The build-time label broke digest reproducibility | Deterministic build (commit-time `SOURCE_DATE_EPOCH`, rewritten layer timestamps, no attestations in the image, hash-based `.pyc`, pinned packages); only deterministic labels; build time in an external record; P-0.8 | §2c, §12 |
| A-048 | No enforced total-spend limit; agents could use human credentials | E (forecast) vs W (enforced worst case) vs deadline vs monthly allowance; watchdog with heartbeat; spend records; concurrent-job limit; separate agent user and identity; approval-required studies trigger, nobody impersonates the studies submitter; P-0.4, P-0.5, P-0.9, P-0.10 | §2c, Phase 0, §12, §14 #17 #22 #23 |
| A-049 | Write-once outputs made a crashed task unretryable | Attempt-specific prefixes; `COMPLETE.json` as the single create-only commit; concurrent-attempt rule; orphan handling; sequence-numbered immutable checkpoints; P-0.7 rewritten | §2c |
| A-050 | P-2.12 workload; reuse of S2; routing rule | Power from the same 3,000 S2 datasets; Besag–Clifford sequential p-values; workload table (32,000 calibrations dominate); pilot inside the confirmatory sequence; preregistered fallback sizes with their operating characteristics; exact routing rule (lower bound ≥ 0.90) | 2c, 2e, §14 #19, Appendix A |

**Where v7.2 goes beyond the ninth review:**
- **The two checks shared one flag but not one error budget.** Holm was applied to each check separately, so the combined false-flag rate could approach 0.10 while P-2.12 demanded 0.05. One Holm family over both checks fixes it. The review didn't raise this.
- **Exactness comes from testing standardized innovations.** Rotating raw, autocorrelated residuals can never be exact, because the wrap-around joins two samples that were never adjacent. Under the noise model's own assumption the standardized innovations are i.i.d., and rotation is then exact.
- **An exact branch survives closed-loop operation.** Simulating the cross-fitted model and its controller from the setpoints gives features that are independent of the measurement noise, even though the logged commands are not.
- **Pointwise independence is not series independence.** The lag rule makes each feature independent of the residual it is paired with, but rotation pairs features with other residuals. So lagged measured features are labelled `approximate` rather than claimed exact.
- **Power costs nothing extra.** Each S2 dataset already records both its false flags and its detections. Using all 3,000 is free and more precise than a separate 300.
- **Sequential p-values cut the permutation work about eighteenfold under the null** (Besag–Clifford), with no loss of validity. But the calibrations, not the permutations, dominate the cost, which is why the workload table and the pilot exist.
- **Predictions are compared at the actual measurement time,** not at a nominal horizon. A half-sample timing error otherwise adds a systematic error to fast channels.
- **Labels weren't the only source of digest drift.** Provenance attestations, layer timestamps and `.pyc` timestamps change digests too, and the build now controls all of them.
- **Jobs submitted around the runner are cancelled.** Without spend records, a job submitted by hand would escape every submission-time check.
- **Unreconciled jobs are counted at their worst case,** so the billing export's delay can't hide spending from the monthly allowance.
- **Browser sessions are credentials.** An agent driving a browser that is signed in to your Google account could approve its own job. So agents never use the console.

### v7 → v7.1 (eighth review): amendments A-038 to A-044
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-038 | Cyclic-shift validity; P-2.12 criterion | Residuals shifted, features fixed; per-segment validity conditions and stationarity screen; same offset for all channels; full refit for each of B = 1,000 permutations; (b+1)/(B+1) p-values; Holm for strong family-wise control; `NOT_ASSESSED` fallback and `residual_nonstationary` records; P-2.12 as a quantitative Monte Carlo with Clopper–Pearson rules | 2c, 2e, §14 #16 #19 |
| A-039 | Noise-floor confidence bound | Floor source recorded (hover, bench, spec); stationary block bootstrap of numerator and denominator, with block length from squared innovations; Holm | 2c |
| A-040 | `nearest_rank()` input contract | Rejects empty input, q outside [0, 1], non-finite and non-numeric values; tie test; banned-API lint | §0, Phase 0, Appendix A |
| A-041 | State-space branch verification | Continuous-time model with Van Loan discretization at each Δt; segment reinitialization; partial-measurement updates; same filter on the Jacobian; P-2.11b (the VAR tests become P-2.11a) | 2c, 2e |
| A-042 | Singular p_eff; reduced χ² interpretation | PSD prior check; thresholded pseudoinverse with recorded rank and cutoff; `unavailable` when unstable; reduced χ² labelled a conditional plug-in diagnostic; full-procedure parametric bootstrap; ν_min = max(10, 10·p_eff) | 2b |
| A-043 | Cloud as the authoritative platform | §2c: Cloud Build T1, Cloud Batch T2/T3, image digests, clean-revision rule, job schema with cost, concurrency, retry and integrity fields, manifests, two projects with quotas, least-privilege IAM, write-once results, cloud data governance; P-0.3 to P-0.7; Phase 4's authoritative environment, P-4.6 and P-4.7 | §2, §2a, §2c, Phase 0, Phase 4, 5a, §12, §14 |
| A-044 | Conformal windows and missing data | Window construction, whole-window validity, session eligibility, missingness audit that can shrink scope, sealed-exclusion limit | 5e, §14 #20 |

**Where v7.1 goes beyond the eighth review:**
- **Shifting the residuals, not the features, is what makes nonstationary missions testable.** The review was right that shifting a mission profile breaks the null. Under H₀ the *residual* is the noise, and it is the series that needs shift-invariance. Mission features can stay exactly as flown. This keeps most real data assessable instead of routing it to `NOT_ASSESSED`.
- **Holm instead of a max-statistic.** Holm controls the family-wise error strongly under any dependence among valid p-values, with no subset-pivotality argument to justify.
- **Ridge is primary so the procedure is affordable.** With a closed-form leave-one-session-out solution, 1,000 full refits per test, and 3,000 Monte Carlo datasets, become a feasible cloud job rather than a reason to cut corners.
- **The bench floor is biased.** A vehicle at rest with thrusters off is quieter than one flying, so the floor source is recorded and hover data preferred.
- **Missingness can shrink the scope.** If a sensor drops out mostly during aggressive maneuvers, the scope statement loses that region. The review asked only that missing outputs not ease the score.
- **Budgets don't stop spending; quotas and IAM do.** Two projects, low regional CPU quotas, and a studies submitter that only your account can impersonate are hard limits. Billing alerts are only alerts.
- **Retries recompute identically.** Task seeds depend on the task index, never the attempt, and write-once objects with complete-manifest checks make retries idempotent.
- **Bitwise claims are scoped to a CPU series.** Different instruction sets take different BLAS paths, so the machine series, minimum CPU platform and thread settings are part of the environment.

### v6.1 → v7 (seventh review): amendments A-030 to A-037
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-030 | Reused variable m | m_data (whitened innovations) and M_family (T2 family size), defined once in §0 and used everywhere | §0, 2b, 2c, 2d, §14, Appendix A |
| A-031 | Standard BlueROV2 actuation claim | Controllable axes computed from B; the "no pitch and roll" sentence withdrawn (the standard frame is expected to have roll); P-6.17 | 6A |
| A-032 | Neutral-buoyancy theorem | P-3.6 requires W = B exactly; a measured tolerance only labels the vehicle `approximately_neutral`; W ≠ B test added | Phase 3 |
| A-033 | Within-session percentile | All percentiles, quantiles and medians are nearest-rank order statistics (⌈q·n⌉-th smallest); minimum 10 windows per scored session; P-0.2 | §0, 5e, 6C, Phase 0 |
| A-034 | Discrepancy-test multiplicity | Max-statistic (Westfall–Young) cyclic-shift permutation test across channels; flag needs adjusted significance and R² > R²*; Holm on the noise-floor ratio; leave-one-session-out CV | 2c, P-2.12, §14 #16 |
| A-035 | Effective degrees of freedom | p_eff labelled a local linear-Gaussian approximation; strongly active coordinates removed, weakly active kept; `undefined` / `insufficient_dof` handling that blocks `FIT_ACCEPTED` | 2b |
| A-036 | Appendix A defensiveness | `sustained_n()` handles an empty failing set and returns None when no sustained value exists within n_max; `first_n()` is bounded | Appendix A |
| A-037 | Edition | v7 consolidation; P-0.1 manifest also checks the notation block | Header, §16 |

**Where v7 goes beyond the seventh review:**
- **The permutation null keeps the time structure.** Shuffling samples would make a test on autocorrelated residuals reject far too often. Cyclic shifts of at least the decorrelation time are the standard remedy, and P-2.12 checks the family-wise false-flag rate empirically.
- **A discrepancy flag needs both significance and size.** A tiny but significant R² on a long recording no longer caps a fit; a large R² that could be chance doesn't either.
- **Percentile rules are made testable.** Nearest-rank is defined once, in one function with hand-computed tests, and sessions too short for their 90th percentile to differ from their maximum are excluded by a pre-written rule.
- **The W ≠ B test proves the precondition matters.** It shows the vehicle does not come to rest, which is why the theorem can't be stretched to "approximately neutral".

### v6 → v6.1 (sixth review): amendments A-015 to A-029
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-015 | P0-1, V6-07 | `chi2_data`, `prior_penalty` and `normalized_optimization_objective` kept separate; f̃_opt no longer called reduced χ²; reduced χ² reported with p_eff degrees of freedom; P-2.10 restated as equivalence with s_f′ = c·s_f; restart rule renamed a cost-equivalence tolerance | 2b, 2c, 2e |
| A-016 | V6-08 | m counted after masked rows, VAR lag rows and channel exclusions; tested in P-2.11 | 2b, 2c |
| A-017 | V6-09 | Newton decrement only on a positive-definite free subspace, else `unavailable`, never a verdict input | 2b |
| A-018 | V6-02 | Discrepancy check (residual predictability from motion and command; independent noise floor); new residual-adequacy fit gate; P-2.12 | 2c, 2e |
| A-019 | P0-2 | One joint conformal score, envelope × all outputs × all horizons; exact per-window score; Option B with split α; within-session vs across-session stated | 5e |
| A-020 | P0-3 | P-5.3 tests Zₖ = 1{Sₖ ≤ q} by exact binomial over independent sessions; windows never counted as units; power table | 5e, §14 #15 |
| A-021 | P0-4 | P-3.6 restricted to roll/pitch minimum and reduced-attitude (ν, tilt) stability; no position or heading stability claimed for a neutrally buoyant free vehicle | Phase 3 |
| A-022 | P0-5 | Inversion contract numbered IC-1 to IC-10 with tests, quantization made explicit | 6A |
| A-023 | V6-01 | Internal predictive-uncertainty use needs `uncertainty.predictive ≥ EXPLORATORY` too | §3 |
| A-024 | V6-03, V6-04 | Positive and negative axis authority computed separately; all allocator tolerances in normalized wrench coordinates | 6A |
| A-025 | V6-05, V6-10 | Golden-case reference provenance; `self_reference` cases guard change only; each supported capability needs an independent case | Phase 4 |
| A-026 | V6-06 | Disjoint pilot and confirmatory scenario sets; confirmatory seed committed after the sampler freezes | 6D |
| A-027 | V6-11 | Legacy fleet benchmark: `HISTORICAL_REFERENCE` and `historical_consistency`, never called reproduction | 6B |
| A-028 | §4 of review | T2 family and strata hashed in the preregistration before any synthetic fit; hard outputs can't be dropped | 2d |
| A-029 | §6 of review | Phase 0 adds the pinned environment and the bundle schema skeleton; Phase 1 and 2a named as next | Phase 0 |

**Note on P0-5:** the inversion contract was in v6 (6A); the reviewed copy lacked it, the same truncation as §16 and Appendix A in v5. A-022 numbers it, and P-0.1 now also checks for the IC table.

**Where v6.1 goes beyond the sixth review:**
- **Degrees of freedom made concrete.** The review noted fitting consumes degrees of freedom; v6.1 uses p_eff = tr(A(AᵀA + H_prior)⁻¹Aᵀ), which also handles a prior that only partly constrains a parameter.
- **The neutral-buoyancy stability claim is on a closed subsystem.** Restoring moments and tilt kinematics don't depend on position or heading, so (ν, tilt on S²) is a genuine autonomous system. Its stability is a clean theorem, and it avoids Euler singularities. The test is a tilted vehicle that rights itself while its horizontal position stays displaced.
- **The sealed predictive test's honest power.** Showing 90% session-level coverage takes 29 independent sealed sessions with zero failures. That number goes in front of the data-collection plan now, not after.
- **The discrepancy check has its own power test.** A deliberately omitted actuator lag must trigger it, so "no discrepancy found" means something.
- **Scale invariance extends to acceptance.** Allocator tolerances are normalized too, so P-6.16 covers verdicts, not just the optimum.

### v5 → v6 (fifth review): amendments A-001 to A-014
| Amendment | Review item | Change | Where |
|---|---|---|---|
| A-001 | V5-01 (P0) | Split conformal over three session roles with one frozen score function; exact statement of what is covered; CV+ alternative only with its proven 1 − 2α guarantee; P-5.4 | 5e, 2a, Phase 1 |
| A-002 | V5-02 (P0) | Witness confirmation on the actual objective over a step grid: feasibility, decrease beyond the noise floor, quadratic scaling, first-order residual; linear-scaling decreases fail first order | 2b |
| A-003 | V5-03, V5-13 (P0/P1) | One normalized objective f̃ = χ²/m with a count-based scale; zero-cost and noiseless cases; initial-cost normalization removed; ECnoise floor; invariance test P-2.10 | 2b, 2c |
| A-004 | V5-04 (P0) | `uncertainty` split into `method` (synthetic) and `predictive` (real data, sealed set via P-5.3); use table updated | §3, 2d, 5e |
| A-005 | V5-05 (P0) | Test A (belief-induced, the treatment) separated from Test B (training support, the validity check); fallback triggers on B only | 6C |
| A-006 | V5-06 | Estimation order: segments → initial fit → VAR → innovations → Ledoit–Wolf per regime → same filter on residuals and Jacobian → refit; state-space model for irregular sampling; P-2.11 | 2c |
| A-007 | V5-07 | Scale and uncertainty influence against engineering thresholds; prediction-critical weak directions fail the identifiability gate | 2d, 2c, 2e |
| A-008 | V5-08, V5-09 | Wrench residuals normalized by axis authority before priorities; P-6.16; the full thrust-inversion contract restored, with declared round-trip tolerances (P-6.13) | 6A |
| A-009 | V5-10 | FleetEnv integration acceptance P-6.15, six criteria | 6B, §3 |
| A-010 | V5-12 (fleet) | Fixed-benchmark vs scenario-population estimands; pigeonhole bootstrap for the population | 6D |
| A-011 | V5-11 | RNG key includes episode, event and draw; SHA-256 key derivation; event identity for policy-caused events; four-part P-6.14 | 6C |
| A-012 | V5-12 (compat) | Versioned golden suites per capability and backend; P-4.5; refusal at load | Phase 4, §3 |
| A-013 | §3 of review | Sustained N checked to 5,000 (values unchanged); m = 24 and 48 added; fit-cost table; strata as the main cost lever | 2d, Appendix A |
| A-014 | V5-14 | Document manifest and P-0.1; plan hash in the ledger; Appendix A committed as its own script | Header, Phase 0 |

**Note on V5-14:** §16 and Appendix A were present in the v5 file. The reviewer's pasted copy was cut short, which is exactly the failure P-0.1 now guards against.

**Where v6 goes beyond the fifth review:**
- **Test A is the treatment, not a defect.** Swapping the teammate belief is *supposed* to change observations. The only question that should change the training protocol is Test B: has the policy left its training support? v5 (and the review) left this ambiguous, and triggering the fallback on Test A would have punished the very effect being measured.
- **Valid predictive conformal also needs θ fit without the calibration sessions.** The review fixed the envelope score; v6 also applies it to the predictive intervals. The bundle therefore ships the θ fit on proper-training sessions, and the training-data cost is decided in the preregistration.
- **Tolerances get statistical units.** Restart cost agreement became |Δχ²| ≤ 1 instead of v5's arbitrary 10⁻³ relative difference. (v6.1, A-015: this is a preregistered cost-equivalence tolerance, not a unit of statistical evidence, and f̃ is no longer called χ²/m once a prior is present.)
- **A decrease is not automatically curvature.** If the witness decrease scales linearly with the step, the restart fails first order instead. Both reject it, but the report gives the right reason.
- **Policy-caused events need their own identity.** A message that exists in only one arm must not shift the randomness of the messages both arms share. Keying by (sender, receiver, sequence, attempt) does this.
- **The coverage study's cost is mostly strata.** Halving strata halves the fits, while halving the family barely moves N (515 → 474; 560 → 504 under A-086). That is the lever that keeps T2 from becoming six months.
- **Unit invariance** is tested for the allocator, like the objective.

### v4 → v5 (fourth review)
- **Sample sizes:** sustained values.
- **Statuses:** three independent ones.
- **Curvature:** a feasible-witness search.
- **Validation scope:** Option A vs B.
- **Q-A:** generic training with a deployment-plausible fallback; matched RNG.
- **Capabilities:** structured support records.
- **Parameters:** fixed ones handled; unbounded ones scaled.
- **Physics:** frame-explicit current; world origin and datum; rotation matrices or quaternions internally; the stability claim scoped.
- **Statistics and identifiability:** session-level envelope; restart thresholds; analytic gradient reference; prior-influence denominator; Ledoit–Wolf.
- **Envelope and actuation:** envelope variable list; inversion segments; classifier preregistration.
- **Plan control:** change control (§16).

### Earlier versions
- **v3 → v4:**
  - **Physics:** element-wise damping; separate body and world frames; scoped restoring claim.
  - **Allocation:** lexicographic infeasible branch.
  - **Calibration and uncertainty:** exact coverage sizes; critical cone; preflight vs final identifiability; within-recording statistics; multichannel noise.
  - **Validation:** frozen envelope; sign-flip estimand.
  - **Capabilities:** core + flags + evidence classes.
  - **Fleet:** Q-A training belief; equivalence-style shift test.
  - **Plan:** tiers.
- **v2 → v3:**
  - **Allocation:** lexicographic exact branch.
  - **Data:** two axes; split sufficiency; three-level identity; OBSERVED/NOMINAL.
  - **Calibration:** coverage with width; whitened SVD; direction-based stability; full-Hessian curvature.
  - **Validation:** cluster floor; envelope metric; sealed set.
  - **Fleet:** Q-A/Q-B.
  - **Reproducibility and process:** frozen tolerances; eligibility; honest merge gate; analytic tests.
- **v1 → v2:**
  - **Calibration:** fit/validation split; scaled stationarity; F-22.
  - **Physics and allocation:** scoped physics; the P-6.4 counterexample.
  - **Fleet:** packet lifecycle; process-isolated non-oracle; confirmatory/exploratory fleet.
  - **Validation:** cluster inference; three metrics; physical track; F-23.
  - **Process:** baselines; repo jobs; snapshots; rollback.

---

## 16. Plan change control

The plan is frozen as the implementation specification. Changes are made only by **numbered amendments** in `proofs/PLAN_AMENDMENTS.md`, starting with A-001 to A-103 above. Each amendment records:
- what changes, and why;
- what evidence prompted it;
- which ledger claims and preregistrations it affects;
- the date.

This is the same discipline as preregistration amendments. Amendments may never relax a frozen tolerance, threshold, scope rule or preregistered analysis **after** the data it governs has been seen; such a change makes the affected result exploratory.

When amendments accumulate, they may be consolidated into a new edition (as v6 consolidates A-001 to A-014, v6.1 adds A-015 to A-029, v7 adds A-030 to A-037, v7.1 adds A-038 to A-044, v7.2 adds A-045 to A-050, v8 adds A-051 to A-057, v8.1 adds A-058 to A-063, v8.2 adds A-064 to A-070, v8.3 adds A-071 to A-078, v8.4 adds A-079 to A-083, v8.5 adds A-084 and A-085, v8.6 adds A-086 to A-089, v8.7 adds A-090, v8.8 adds A-091 and A-092, v8.9 adds A-093, v8.10 adds A-094 and A-095, v8.11 adds A-096, v8.12 adds A-097, v8.13 adds A-098 and A-099, v8.14 adds A-100, v8.15 adds A-101, v8.16 adds A-102, v8.17 adds A-103, v8.18 adds A-104, v8.19 adds A-105, v8.20 adds A-106, and v8.21 adds A-107), which changes no content beyond the amendments. Architectural rewrites need a new major version and an explicit reason why an amendment can't do. **v8 is the one exception:** its major number marks the freeze candidate at the owner's request, and it changes no architecture; it is a consolidation like v6.1, v7.1, v7.2, v8.1, v8.2, v8.3, v8.4, v8.5, v8.6, v8.7, v8.8, v8.9, v8.10, v8.11, v8.12, v8.13, v8.14, v8.15, v8.16, v8.17, v8.18, v8.19, v8.20 and v8.21. The plan's SHA-256 in the ledger is updated with each amendment, and P-0.1 re-runs.

---

## Appendix A: plan calculations (committed in Phase 0 as `proofs/plan_calcs/coverage_power.py`)

```python
"""Every computed number in the plan. Run: python coverage_power.py"""
import math
import numpy as np
from scipy import stats

# --- P-2.6: exact-binomial power of the one-sided Clopper-Pearson acceptance test ---
def power(n, alpha, p_true=0.95, p_min=0.90):
    """P(lower one-sided (1-alpha) CP bound >= p_min) when coverage is p_true."""
    xs = np.arange(1, n + 1)
    lower = stats.beta.ppf(alpha, xs, n - xs + 1)
    passing = xs[lower >= p_min]
    return 0.0 if passing.size == 0 else stats.binom.sf(passing.min() - 1, n, p_true)

N_MIN, N_MAX = 20, 5000

def first_n(alpha, target=0.80, n_min=N_MIN, n_max=N_MAX):
    """Smallest N in [n_min, n_max] with power >= target, or None if there is none."""
    for n in range(n_min, n_max + 1):
        if power(n, alpha) >= target:
            return n
    return None

def sustained_n(alpha, target=0.80, n_min=N_MIN, n_max=N_MAX):
    """Smallest N such that power >= target for every N' in [N, n_max].
    Returns n_min if no N in range fails, and None if power is still below
    target at n_max (no sustained value exists within the checked range)."""
    ns = np.arange(n_min, n_max + 1)
    pw = np.array([power(int(n), alpha) for n in ns])
    failing = np.flatnonzero(pw < target)
    if failing.size == 0:
        return n_min
    if failing[-1] == ns.size - 1:
        return None
    return int(ns[failing[-1] + 1])

# defensive checks (A-036)
assert sustained_n(0.05, target=0.0) == N_MIN                       # nothing fails
assert sustained_n(0.05, target=0.80, n_max=100) is None             # never reaches 80% by N=100
assert first_n(0.05, target=0.80, n_max=100) is None

for M_family in (1, 10, 24, 48, 50, 96, 100, 400):   # Bonferroni over M_family claims, family-wise 0.05
    a = 0.05 / M_family
    print(f"M_family={M_family:4d}  first={first_n(a)}  sustained={sustained_n(a)}")
# expected sustained: 1:203 10:365 24:422 48:474 50:475 96:515 100:528 400:621
# (identical with n_max=1500)

# --- P-2.6 / A-086: N so that the whole family passes, not each claim ---
for M_family, strata in ((24, 4), (48, 4), (96, 8)):
    n = sustained_n(0.05, target=0.80 ** (1 / M_family), n_max=1500)
    old = sustained_n(0.05 / M_family, n_max=1500)
    print(f"M_family={M_family}: old N {old}, family passes {power(old, 0.05 / M_family) ** M_family:.1e} if independent;"
          f" new N {n} (no correction), {n * strata} fits")
# expected: old 422/474/515; new 459/504/560; fits 1836/2016/4480

# --- P-5.3 / A-086: does an exactly correct conformal method pass the sealed test? ---
def sealed_pass(n_c, n_s, p_req, alpha=0.10):
    k = math.ceil((n_c + 1) * (1 - alpha))
    xs = np.arange(1, n_s + 1); ok = xs[stats.beta.ppf(0.05, xs, n_s - xs + 1) >= p_req]
    if ok.size == 0:
        return 0.0
    c = np.linspace(0, 1, 20001)[1:-1]                                   # coverage given the calibration draw
    return float(np.trapezoid(stats.beta.pdf(c, k, n_c + 1 - k) * stats.binom.sf(ok.min() - 1, n_s, c), c))
print("all-pass rule, n_C = 9:", [round(9 / (9 + n), 2) for n in (9, 14, 29)])
for p_req, n_c in ((0.6, 9), (0.6, 19), (0.7, 9), (0.7, 19), (0.8, 9)):
    print(f"p_req {p_req}, n_C {n_c}:", " ".join(f"{sealed_pass(n_c, n_s, p_req):.2f}" for n_s in (10, 15, 20, 30, 40)))
# expected: 0.5 0.39 0.24; 0.6/9: 0.74 0.77 0.80 0.90 0.92; 0.7/19: ... 0.81 at n_S = 40

# --- 2d: synthetic-fit cost of candidate T2 families ---
for label, M_family, strata in (("6x2x8", 96, 8), ("6x2x4", 48, 4), ("3x2x4", 24, 4)):
    n = sustained_n(0.05 / M_family)
    print(f"{label}: {n} per stratum, {n * strata} fits")   # 4120, 1896, 1688

# --- 5c: sign-flip resolution floor, overall and per region under Option B ---
for R in (1, 2, 4, 8):
    G = 1
    while 2 / 2**G > 0.05 / R:
        G += 1
    print(f"R={R}: G >= {G}")                 # expected 6, 7, 8, 9

# --- 5e: split conformal with n_C calibration sessions ---
for n_c, alpha in ((4, 0.20), (9, 0.10), (19, 0.05)):
    k = math.ceil((n_c + 1) * (1 - alpha))
    print(f"n_C={n_c}: finest level {1 - 1/(n_c + 1):.3f}; at 1-alpha={1 - alpha:.2f} "
          f"use the {k}-th smallest score; coverage = {k/(n_c + 1):.3f} exactly without ties (>= with ties)")

# --- 5e / P-5.3: sealed sessions needed for a session-level coverage claim ---
for n in (5, 10, 15, 20, 29):
    print(f"n_S={n} all passing: 95% lower bound {0.05 ** (1 / n):.3f}")   # .549 .741 .819 .861 .902
for p_req in (0.7, 0.8, 0.9):
    print(f"lower bound >= {p_req}: {math.ceil(math.log(0.05) / math.log(p_req))} sessions")  # 9, 14, 29

# --- §0 / P-0.2: nearest-rank order statistics, with the input contract (A-040) ---
import numbers
from fractions import Fraction

_LEVEL_GRID = 1000                    # a float q stands for a level with at most three decimals (A-092)
_LEVEL_SNAP = Fraction(1, 10**12)     # ...and must lie within 1e-12 of it

def _exact_value(x):
    """x as an exact Fraction, so ints of any size and floats of any precision compare exactly (A-092).
    Raises ValueError for a non-finite value."""
    if isinstance(x, numbers.Integral):
        return Fraction(int(x))
    if isinstance(x, numbers.Rational):
        return Fraction(int(x.numerator), int(x.denominator))
    try:                                            # every Python and NumPy float type, longdouble included,
        n, d = x.as_integer_ratio()                 # gives its exact value without rounding to 64 bits
    except (ValueError, OverflowError):
        raise ValueError(f"non-finite value: {x!r}") from None
    except AttributeError:                          # another Real type: its float value, if finite
        f = float(x)
        if not math.isfinite(f):
            raise ValueError(f"non-finite value: {x!r}") from None
        n, d = f.as_integer_ratio()
    return Fraction(int(n), int(d))

def _exact_level(q):
    """q as an exact Fraction in [0, 1] (A-092)."""
    if isinstance(q, bool) or not isinstance(q, numbers.Real):
        raise TypeError("q must be a real number")
    if isinstance(q, numbers.Integral):
        level = Fraction(int(q))
    elif isinstance(q, numbers.Rational):
        level = Fraction(int(q.numerator), int(q.denominator))
    else:
        x = float(q)
        if not math.isfinite(x):
            raise ValueError("q must be finite")
        level = Fraction(round(x * _LEVEL_GRID), _LEVEL_GRID)
        if abs(Fraction(x) - level) > _LEVEL_SNAP:
            raise ValueError("a float q must be a level with at most three decimals; "
                             "pass a fractions.Fraction for any other level")
    if not 0 <= level <= 1:
        raise ValueError("q must satisfy 0 <= q <= 1")
    return level

def nearest_rank(values, q):
    """The q-quantile as the ceil(q*n)-th smallest value (k >= 1); no interpolation.
    The rank is computed in exact rational arithmetic (A-092).
    Raises ValueError for empty input, q outside [0, 1], a float q that isn't a three-decimal level,
    or non-finite values; TypeError for non-numeric values (bools and strings included)."""
    level = _exact_level(q)
    v = list(values)
    if not v:
        raise ValueError("empty input")
    for x in v:
        if isinstance(x, bool) or not isinstance(x, numbers.Real):
            raise TypeError(f"non-numeric value: {x!r}")
    keyed = sorted(((_exact_value(x), i) for i, x in enumerate(v)))   # exact order; ValueError if non-finite
    k = max(1, math.ceil(level * len(v)))
    return v[keyed[k - 1][1]]

assert nearest_rank(range(1, 38), 0.90) == 34      # 37 windows -> 34th smallest
assert nearest_rank([5], 0.90) == 5
assert nearest_rank(range(1, 11), 0.90) == 9       # q*n exactly 9 -> 9th smallest
assert nearest_rank(range(1, 11), 0.50) == 5       # median of 10 -> 5th smallest
assert nearest_rank([1, 1, 3, 4], 0.50) == 1       # ties
assert nearest_rank([3, 1, 2], 0.0) == 1 and nearest_rank([3, 1, 2], 1.0) == 3
assert nearest_rank(np.array([2.0, 7.0, 4.0]), 0.5) == 4.0   # NumPy scalars accepted
assert nearest_rank(range(1, 21), 1 - 0.95) == 1   # q*n = 1 exactly; plain float arithmetic gives 2 (A-092)
assert nearest_rank(range(1, 101), 0.07) == 7      # 0.07*100 is 7.000000000000001 in floating point
assert nearest_rank(range(1, 21), Fraction(1, 20)) == 1 and nearest_rank([10**400, 1], 1) == 10**400
for mixed in ([np.float64(1), 10**400], [10**400, np.float64(1)]):
    assert nearest_rank(mixed, 1) == 10**400        # NumPy floats mixed with huge ints: no OverflowError
for mixed in ([np.float64(2**53), 2**53 + 1], [2**53 + 1, np.float64(2**53)]):
    # compare exact values: == between a NumPy float and an int rounds the int, and can't see the error
    assert _exact_value(nearest_rank(mixed, 1)) == 2**53 + 1    # exact order whatever the input order
    assert _exact_value(nearest_rank(mixed, 0)) == 2**53

class _Wide(float):                                 # stands in for np.longdouble wider than 64 bits (x86 Linux)
    def __new__(cls, value):
        obj = super().__new__(cls, float(value))
        obj.exact = Fraction(value)
        return obj
    def as_integer_ratio(self):
        return self.exact.numerator, self.exact.denominator
a, b = _Wide(Fraction(1, 3)), _Wide(Fraction(1, 3) + Fraction(1, 10**30))   # equal once rounded to 64 bits
for pair in ([a, b], [b, a]):
    assert nearest_rank(pair, 1) is b and nearest_rank(pair, 0) is a           # exact order, either input order
for bad_values, bad_q, err in (([], 0.5, ValueError), ([1, 2], 1.5, ValueError),
                               ([1, 2], -0.1, ValueError), ([1, float("nan")], 0.5, ValueError),
                               ([1, float("inf")], 0.5, ValueError), ([1, True], 0.5, TypeError),
                               ([1, "2"], 0.5, TypeError), ([1, 2], "0.5", TypeError),
                               ([1, 2], 0.0505, ValueError), ([1, 2], float("nan"), ValueError),
                               ([1, 2], Fraction(3, 2), ValueError)):
    try:
        nearest_rank(bad_values, bad_q)
    except err:
        pass
    else:
        raise AssertionError(f"nearest_rank({bad_values!r}, {bad_q!r}) should raise {err.__name__}")

# --- P-2.12: Monte Carlo acceptance rules (A-038, A-050) ---
def cp_upper(x, n, a=0.05):
    return 1.0 if x == n else stats.beta.ppf(1 - a, x + 1, n - x)
def cp_lower(x, n, a=0.05):
    return 0.0 if x == 0 else stats.beta.ppf(a, x, n - x + 1)
def upper_rule_pass(n, U, rate):
    """P(one-sided 95% CP upper bound <= U) when the true rate is `rate`."""
    x_max = max(x for x in range(n + 1) if cp_upper(x, n) <= U)
    return stats.binom.cdf(x_max, n, rate)
def lower_rule_pass(n, L, rate):
    """P(one-sided 95% CP lower bound >= L) when the true rate is `rate`."""
    x_min = min(x for x in range(n + 1) if cp_lower(x, n) >= L)
    return stats.binom.sf(x_min - 1, n, rate)

for n, U in ((3000, 0.065), (1500, 0.070), (1000, 0.075)):      # the preregistered size table
    print(f"N={n}: false flags (upper <= {U}) P(pass) {upper_rule_pass(n, U, 0.05):.3f} at 0.05,"
          f" {upper_rule_pass(n, U, 0.08):.3f} at 0.08; power from the same S2 (lower >= 0.80)"
          f" {lower_rule_pass(n, 0.80, 0.85):.3f} at 0.85, {lower_rule_pass(n, 0.80, 0.80):.3f} at 0.80")
print(f"power at N=3000, true 0.82: {lower_rule_pass(3000, 0.80, 0.82):.3f}")
# expected: 3000: 0.968 0.000 1.000 0.047 | 1500: 0.942 0.001 1.000 0.049 | 1000: 0.949 0.013 0.993 0.043 | 0.868
for rate in (0.95, 0.90):                                       # S3 routing: lower >= 0.90 on 300 datasets
    print(f"routing, true {rate}: P(pass) = {lower_rule_pass(300, 0.90, rate):.3f}")
# expected: 0.95 -> 0.951 ; 0.90 -> 0.046

# --- 2c / A-050, A-051: Besag-Clifford sequential p-values (h = 10, B_max = 2,000) ---
h_bc, B_bc = 10, 2000
k_bc = np.arange(B_bc)
def bc_mean_draws(p):
    """E[min(T, B_max)], T = permutations until h exceedances, each exceeding w.p. p."""
    return stats.binom.cdf(h_bc - 1, k_bc, p).sum()
grid = (np.arange(2000) + 0.5) / 2000                            # p ~ Uniform(0, 1) under an exact null
mean_null = float(np.mean([bc_mean_draws(p) for p in grid]))
print(f"mean permutations per null channel per fold: {mean_null:.1f} (B_max: {B_bc})")
assert 60 < mean_null < 65
# expected: ~62.5

# --- 2c / A-051: the 2*mean fold merge keeps the smallest Holm step reachable ---
K_cf, m_ch = 5, 6
holm_min = 0.05 / (2 * m_ch)                                     # 12 hypotheses: two checks x six channels
floor_fold = 1 / (B_bc + 1)
assert 2 * floor_fold < holm_min                                 # all folds at their floor: reachable
slack = K_cf * holm_min / 2 - (K_cf - 1) * floor_fold            # one fold may sit this high
print(f"smallest Holm step {holm_min:.5f}; merged floor {2 * floor_fold:.5f}; one fold may reach {slack:.4f}")
assert 2 * (1 / 1001) < holm_min and K_cf * holm_min / 2 - (K_cf - 1) / 1001 < 0.0075   # B_max = 1,000 had little room
# expected: 0.00417; 0.00100; 0.0084

# --- P-2.12 / A-050, A-057: workload, expected versus worst case ---
null_ch = mean_null + 1
per_exact_S1 = K_cf * m_ch * null_ch
per_exact_S2 = K_cf * ((m_ch // 2) * null_ch + (m_ch // 2) * (B_bc + 1))
per_worst = K_cf * m_ch * (B_bc + 1)
planning = 1500 * per_exact_S1 + 1500 * per_exact_S2 + (1500 + 1500 + 300 + 100 + 2000) * per_worst
worst = (6400 + 2000) * per_worst
print(f"refits per dataset run: S1 exact {per_exact_S1:,.0f}, S2 exact {per_exact_S2:,.0f}, worst {per_worst:,}")
print(f"total refits: planning {planning / 1e6:,.0f} M, worst {worst / 1e6:,.0f} M")
for label, n in (("planning", planning), ("worst", worst)):
    vh = n * 0.010 / 3600
    print(f"ridge at 10 ms, {label}: {vh:,.0f} vCPU-h, ~${vh * 0.04:,.0f}")
calibrations = K_cf * 6400
for c_fit_min in (3, 30):
    vcpu_h = calibrations * c_fit_min / 60
    print(f"calibrations ({calibrations}) at {c_fit_min} vCPU-min: {vcpu_h:,.0f} vCPU-h, ~${vcpu_h * 0.04:,.0f}")
# expected: 1,905 / 30,967 / 60,030; 373 M / 504 M; 1,037 vCPU-h ~$41 / 1,401 ~$56; 1,600 ~$64 / 16,000 ~$640

# --- §2c / A-055, A-062, A-068, A-069: W from every resource, over the VM lifetime (illustrative prices) ---
def worst_case_W(task_count, parallelism, wall_clock_h, l_watch_h, vm_price_h, disk_gb, disk_price_gb_month,
                 log_gib, log_price_gib, out_gb, retention_months, storage_price_gb_month,
                 class_a_ops=0, class_b_ops=0, a_price_1000=0.005, b_price_1000=0.0004, egress_price_gb=0.0):
    n_vm = min(task_count, parallelism)                          # one task per VM, no packing assumed (A-062)
    t_life = wall_clock_h + l_watch_h
    vm = n_vm * t_life * vm_price_h
    disk = n_vm * t_life * disk_gb * disk_price_gb_month / 730
    ops = class_a_ops / 1000 * a_price_1000 + class_b_ops / 1000 * b_price_1000                    # A-068
    export = out_gb * egress_price_gb                            # one download to the archive drive (A-069)
    return vm + disk + log_gib * log_price_gib + out_gb * retention_months * storage_price_gb_month + ops + export
W_args = dict(task_count=1000, parallelism=10, wall_clock_h=16.5, l_watch_h=0.5, vm_price_h=0.20,
                 disk_gb=50, disk_price_gb_month=0.04, log_gib=1, log_price_gib=0.50,
                 out_gb=10, retention_months=12, storage_price_gb_month=0.02)
W = worst_case_W(**W_args)
W_full = worst_case_W(**W_args, class_a_ops=112_000, class_b_ops=120_000, egress_price_gb=0.12)
print(f"W: 10 VMs x (16.5 h + 0.5 h) + disks + 1 GiB logs + 10 GB kept 12 months: ${W:.2f}")
assert abs(W - 37.37) < 0.01
print(f"W with storage requests and the archive export: ${W_full:.2f}")
assert abs(W_full - 39.17) < 0.01
n_vm_quota = 32 // 4                                             # 32-vCPU quota, 4-vCPU machine type
r_max = n_vm_quota * (0.20 + 50 * 0.04 / 730)                    # whole machine plus boot disk (A-062)
for hours, label in ((24, "24 h response"), (14 * 24, "14 days, Batch's own limit")):
    print(f"spend-rate cap {r_max:.2f} $/h; exposure over {label}: ${r_max * hours:,.0f}")
# expected: $37.37; $39.17; 1.62 $/h; $39; $545

# --- P-2.14 / A-064, A-086: demonstrating at least 95% coverage (600 datasets, lower bound >= 0.95) ---
for true_cov in (0.99, 0.98, 0.95):
    print(f"coverage >= 0.95 shown, true {true_cov}: P(pass) = {lower_rule_pass(600, 0.95, true_cov):.3f}")
x_need = min(x for x in range(601) if cp_lower(x, 600) >= 0.95)
print(f"needed: {x_need} of 600; nominal level of the 198th of 199: {198 / 200}")
assert x_need == 580
print(f"all 8 tests pass at true 0.98: 600 datasets {lower_rule_pass(600, 0.95, 0.98) ** 8:.2f}, 500 datasets {lower_rule_pass(500, 0.95, 0.98) ** 8:.2f}")
# expected: 1.000, 0.989, 0.032; 580; 0.99; 0.92, 0.81

# --- 2c / A-065: bounding the average parameter error does not bound the error in one dataset ---
def param_bounds(prior_sd, truth_sds, reps=1000, dims=6, m=400, B=199, seed=1):
    """Linear model with a Gaussian prior. Coverage of the realised error e by v8.1's bound, Q_boot, and E."""
    rng = np.random.default_rng(seed); scale = np.logspace(0, -1.2, dims)
    X = rng.standard_normal((m, dims)) * scale; Xh = rng.standard_normal((m, dims)) * scale
    G = Xh.T @ Xh / m; h = 1 / prior_sd ** 2; Ai = np.linalg.inv(X.T @ X + h * np.eye(dims))
    M = h * Ai @ G @ Ai
    q_prior = stats.chi2.ppf(0.95, dims) * np.linalg.eigvalsh((M + M.T) / 2)[-1]
    hits = np.zeros(3)
    for _ in range(reps):
        d = rng.standard_normal(dims); truth = d / np.linalg.norm(d) * truth_sds * prior_sd
        y = X @ truth + rng.standard_normal(m); fit = Ai @ (X.T @ y)
        sd = math.sqrt(((y - X @ fit) ** 2).sum() / (m - dims))
        dev = (X @ fit + sd * rng.standard_normal((B, m))) @ X @ Ai - fit
        e_b = np.einsum("bi,ij,bj->b", dev, G, dev)
        e = (fit - truth) @ G @ (fit - truth)
        mean_bound = np.sort(rng.choice(e_b, (400, B)).mean(axis=1))[379]     # v8.1: 95% bound on the average
        q = np.sort(e_b)[197]                                                 # the 198th smallest
        hits += [e <= mean_bound, e <= q, e <= (math.sqrt(q) + math.sqrt(q_prior)) ** 2]
    return hits / reps
# expected (simulated, seed 1): 0.62/0.990/0.990, 0.60/0.989/1.000, 0.43/0.963/1.000
for prior_sd, truth_sds in ((100.0, 0.0), (0.3, 2.0), (0.1, 3.0)):
    c = param_bounds(prior_sd, truth_sds)
    print(f"prior sd {prior_sd}, truth {truth_sds} sd away: covered by v8.1 {c[0]:.2f}, Q_boot {c[1]:.3f}, E {c[2]:.3f}")
    assert c[0] < 0.75 and c[2] > 0.95
print(f"10 directions: 99% bound / average = {stats.chi2.ppf(0.99, 10) / 10:.2f};"
      f" rho with 2,500 samples = {stats.chi2.ppf(0.99, 10) / 2500:.4f}")

# --- 2c / A-073, A-074: one bound for all channels, and a prior that is wrong ---
for dims in (6, 20):
    print(f"{dims} parameters: the prior's 95% region reaches {math.sqrt(stats.chi2.ppf(0.95, dims)):.2f} prior sd")
def joint_bounds(prior_sd, radius, reps=1000, C=6, dims=6, m=400, cells=8, B=199, seed=1):
    """Six channels sharing six parameters; truth at `radius` prior sd. Joint coverage and conflict rates."""
    rng = np.random.default_rng(seed); scale = np.logspace(0, -1.2, dims); w = m // cells
    X = np.vstack([rng.standard_normal((m, dims)) * scale for _ in range(C)])
    Xh = [rng.standard_normal((m, dims)) * scale * np.repeat(np.linspace(0.4, 1.8, cells), w)[:, None] for _ in range(C)]
    G = np.array([h.T @ h / m for h in Xh])                                               # per channel
    Gc = np.array([h[k * w:(k + 1) * w].T @ h[k * w:(k + 1) * w] / w for h in Xh for k in range(cells)])  # per channel and cell
    A = X.T @ X; hh = 1 / prior_sd ** 2; Ai = np.linalg.inv(A + hh * np.eye(dims)); L = np.linalg.cholesky(A)
    P = hh * Ai; chi = stats.chi2.ppf(0.95, dims) * prior_sd ** 2
    q_prior = lambda GG: np.array([chi * np.linalg.eigvalsh(P @ g @ P)[-1] for g in GG])
    scale_of = lambda GG: np.array([np.trace(Ai @ g) for g in GG])
    S = np.linalg.inv(prior_sd ** 2 * np.eye(dims) + np.linalg.inv(A))
    n = len(X); hits = np.zeros(6)
    for _ in range(reps):
        d = rng.standard_normal(dims); truth = d / np.linalg.norm(d) * radius * prior_sd
        y = X @ truth + rng.standard_normal(n); fit = Ai @ (X.T @ y)
        sd = math.sqrt(((y - X @ fit) ** 2).sum() / (n - dims))
        dev = (A @ fit + (sd * rng.standard_normal((B, dims))) @ L.T) @ Ai - fit          # bootstrap refits
        def bound(GG):
            e_b = np.einsum("bi,cij,bj->bc", dev, GG, dev); sc = scale_of(GG)
            q = np.sort((e_b / sc).max(axis=1))[197] * sc                                 # simultaneous: largest scaled error
            widen = float((q / np.sort(e_b, axis=0)[197]).mean())                          # vs separate 99% bounds
            return q, (np.sqrt(q) + np.sqrt(q_prior(GG))) ** 2, np.einsum("i,cij,j->c", fit - truth, GG, fit - truth), widen
        q, E, e, widen = bound(G); _, E_cell, e_cell, _ = bound(Gc)
        ls = np.linalg.solve(A, X.T @ y); conflict = ls @ S @ ls > stats.chi2.ppf(0.99, dims)
        ok = bool((e <= E).all())
        hits += [bool((e <= q).all()), ok, bool((e_cell <= E_cell).all()), conflict, ok or conflict, widen]
    return hits / reps
for prior_sd, radius in ((100.0, 0.0), (0.1, 3.0), (0.1, 5.0), (0.03, 5.0), (0.03, 10.0)):
    r = joint_bounds(prior_sd, radius)
    print(f"prior sd {prior_sd}, truth {radius} sd: all channels, bootstrap only {r[0]:.3f}, with prior term {r[1]:.3f},"
          f" all cells {r[2]:.3f}; conflict raised {r[3]:.3f}; covered or flagged {r[4]:.3f}")
    assert r[4] >= 0.95
    print(f"  simultaneous bound / separate bounds: {r[5]:.2f}x")
# expected: 3.55, 5.60; joint with prior term 0.989 / 1.000 / 1.000 / 1.000 / 0.932; covered or flagged >= 0.978; widening about 1.1x
print(f"six separate 99% bounds hold together at least {1 - 6 * 0.01:.2f} of the time;"
      f" one separate direction each: bounds {stats.chi2.ppf(1 - 0.01 / 6, 1) / stats.chi2.ppf(0.99, 1):.2f}x wider")
print(f"four bounds quoted together, 580 of 600 at 98.75%: {cp_lower(580, 600, 0.0125):.3f}")
# expected: 0.94, 1.49; 0.946

# --- §2e / A-077: what a clean sweep over V vehicles shows ---
print("vehicles, all passing:", ", ".join(f"{V}: {0.05 ** (1 / V):.2f}" for V in (3, 5, 8, 10, 14)))
# expected: 0.37, 0.55, 0.69, 0.74, 0.81

# --- §2e / A-080: counting sources instead of vehicles ---
def count_units(rows):
    """rows: (source, vehicle, configuration, design, passed). Returns k, V, k_d, D; each vehicle and design counts once."""
    by_v, by_d = {}, {}
    for _, vehicle, _, design, passed in rows:
        by_v[vehicle] = by_v.get(vehicle, True) and passed; by_d[design] = by_d.get(design, True) and passed
    return sum(by_v.values()), len(by_v), sum(by_d.values()), len(by_d)
five = [("s1", "A", "a1", "survey", True), ("s2", "A", "a1", "survey", True), ("s3", "A", "a2", "survey", True),
        ("s4", "B", "b1", "survey", True), ("s5", "B", "b1", "survey", True)]
assert count_units(five) == (2, 2, 1, 1)
assert count_units(five + [("s6", "B", "b2", "survey", False)]) == (1, 2, 0, 1)            # one failing configuration fails the vehicle
wrong, right = 0.05 ** (1 / 5), 0.05 ** (1 / 2)
print(f"five sources, two vehicles, all passing: counted as five {wrong:.2f}, correctly {right:.2f};"
      f" chance of earning the wrong claim when it is just false: {wrong ** 2:.2f}")
print("best case, wave 1: V=3, D=2:", f"{0.05 ** (1 / 3):.2f}, {0.05 ** (1 / 2):.2f};", "waves 1 and 2: V=7, D=5:", f"{0.05 ** (1 / 7):.2f}, {0.05 ** (1 / 5):.2f}")
print(f"possible duplicate, both failed: kept apart {cp_lower(3, 5):.2f}, merged {cp_lower(3, 4):.2f}; report the lower")
# expected: 0.55, 0.22, 0.30; 0.37, 0.22; 0.65, 0.55; 0.19, 0.25

# --- 2c / A-066: screens versus equivalence tests ---
def r2_of_cv(c):                                                 # R^2 of u^2 on the features, Gaussian u, variance spread c
    return c * c / (2 + 3 * c * c)
def ncf_lam(n, c):
    return n * r2_of_cv(c) / (1 - r2_of_cv(c))
q_b = 20
for n in (300, 1000):
    miss = stats.ncf.cdf(stats.f.ppf(0.99, q_b, n - q_b - 1), q_b, n - q_b - 1, ncf_lam(n, 0.20))
    print(f"v8.1 screen misses a 20% variance spread at n={n}: {miss:.2f}")
for n in (1500, 2000, 2500):
    se = 1 / math.sqrt(n); lim = 0.10 - 1.645 * se
    e12 = (2 * stats.norm.cdf(lim / se) - 1) ** 40               # 20 lags of u and 20 of u^2, all must pass
    e3 = stats.f.cdf(stats.ncf.ppf(0.05, q_b, n - q_b - 1, ncf_lam(n, 0.25)), q_b, n - q_b - 1)
    print(f"equivalence at n={n}: P(E1 and E2 pass) {e12:.2f}, P(E3 passes) {e3:.2f}")
print(f"30 junctions can only rule out correlations above {1.645 / math.sqrt(30):.2f}")
# expected: 0.93, 0.48; 0.35/0.83/0.97 and ~1.00; 0.30

# --- §2d / A-069: one drive versus two (illustrative 2% annual failure rate, 30-day replacement) ---
afr = 0.02
print(f"3 years: one drive fails {1 - (1 - afr) ** 3:.3f}; both of two within 30 days {3 * 2 * afr ** 2 * 30 / 365:.5f}")
# expected: 0.059; 0.00020

# --- 2c / A-054, A-059: the three-cornered hat, and why it needs a fourth sensor ---
def hat3(v_ab, v_ac, v_bc):
    return (0.5 * (v_ab + v_ac - v_bc), 0.5 * (v_ab + v_bc - v_ac), 0.5 * (v_ac + v_bc - v_ab))
sig2 = np.array([0.3, 0.5, 0.7, 0.6]) ** 2                       # true variances of sensors a, b, c, d
def pair_vars(cov_ab):
    """Pairwise difference variances when only a and b are correlated."""
    V = np.diag(sig2).astype(float); V[0, 1] = V[1, 0] = cov_ab
    return {(i, j): V[i, i] + V[j, j] - 2 * V[i, j] for i in range(4) for j in range(i + 1, 4)}
ind, cor = pair_vars(0.0), pair_vars(0.05)
assert np.allclose(hat3(ind[0, 1], ind[0, 2], ind[1, 2]), sig2[:3])                  # independent: exact
wrong = hat3(cor[0, 1], cor[0, 2], cor[1, 2])
assert min(wrong) > 0 and not np.allclose(wrong, sig2[:3])       # correlated: all positive, all wrong
print("three sensors, correlated a and b:", [round(x, 3) for x in wrong], "true", [round(x, 3) for x in sig2[:3]])
pairs = sorted(ind)
A4 = np.array([[1.0 if k in ij else 0.0 for k in range(4)] for ij in pairs])         # 6 equations, 4 unknowns
def misfit(pv):
    y = np.array([pv[ij] for ij in pairs]); x, *_ = np.linalg.lstsq(A4, y, rcond=None)
    return float(np.linalg.norm(A4 @ x - y))
assert np.linalg.matrix_rank(A4) == 4 and misfit(ind) < 1e-12 and misfit(cor) > 0.01  # the fourth sensor detects it
print(f"four sensors: misfit independent {misfit(ind):.1e}, correlated {misfit(cor):.3f}")
shared = 0.02                                                    # equal covariance between every pair
com = {ij: ind[ij] - 2 * shared for ij in pairs}
est, *_ = np.linalg.lstsq(A4, np.array([com[ij] for ij in pairs]), rcond=None)
assert misfit(com) < 1e-12 and np.allclose(est, sig2 - shared)   # shared noise: undetectable, estimates too small
print("four sensors, shared noise: misfit", f"{misfit(com):.1e};", "every variance too small by", shared)

# --- 5e / A-046: what the within-session requirement implies for scheduled windows ---
assert math.ceil(0.90 * 80) == 72                                # 80 valid of 100 scheduled: 72 must pass
for f_valid in (1.0, 0.9, 0.8):
    print(f"valid fraction {f_valid}: at least {0.9 * f_valid:.2f} of scheduled windows known to pass")
# expected: 0.90, 0.81, 0.72

# --- 6D: seeds per arm, paired, 80% power, two-sided 5%; conservative s from a 5-seed pilot ---
z = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)
inflate = math.sqrt(4 / stats.chi2.ppf(0.20, 4))        # ~1.558
for delta in (15, 10, 5):
    print(delta, round((z * 15 / delta) ** 2), round((z * 15 * inflate / delta) ** 2))
# expected: 15: 8 / 19   10: 18 / 43   5: 71 / 171

# --- 6A: the single-objective QP counterexample (B=1, tau=1, W=lambda=1, 0<=u<=2) ---
u = np.linspace(0, 2, 200001)
print("argmin", u[np.argmin((u - 1) ** 2 + u ** 2)])    # 0.5: delivers half the request

```
