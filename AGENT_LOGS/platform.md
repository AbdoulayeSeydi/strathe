# platform log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-26 · Independent run of PR 124 (T0-03) at `c2d3388`: passed
Clean detached worktree at exactly `c2d3388129be2af27cb258d20c9002fcf5e1f500`, clean before and after. PC, Python 3.13.5, pytest 9.1.1, PyYAML 6.0.3, NumPy 2.5.2.
- `python -m pytest tests/registry -q`: 306 passed, 0 failed, 0 skipped
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped
- `python scripts/registry_check.py`: `ok: 0 records`, exit 0. There are no records yet, so this says nothing about a real one.

## 2026-12-26 · T0-06 · Packaging and the official image
**Status:** done, for review. Plan §2c (A-047, A-056), Phase 0 step 5. **The image builds from a clean checkout.**

**Files:** `pyproject.toml`, `uv.lock`, `Dockerfile`, `toolchain.lock`, `.dockerignore`, and `tests/packaging/test_packaging.py`. The last isn't in the task's list: the owner
allowed the folder on 26 Dec 2026. **Orchestrator: please add `tests/packaging/` to T0-06.**

**Owner's decisions, 26 Dec 2026:** Python 3.14 (what GitHub's check runs); the downloads (uv, the base image, the Dockerfile frontend, BuildKit, the packages), to the PC only. Nothing was pushed
to a registry.

**What it is:** linux/amd64, `python:3.14.11-slim-trixie`, the 119 locked packages, torch 2.13.0 for CPU only (no GPUs in Cloud Batch, §2c), pytest and ruff for T1, one BLAS thread, user 10001, code owned
by root and read-only to that user. The project's pins are those of `requirements.txt`, and a test keeps them equal. The lock leaves out anything published after 18 Dec 2026. MLflow's usage reporting is off.
The commit is also in `STRATHE_GIT_SHA`, because a container can't read its own labels and §2c wants a job to compare them.

**Sources of the constants:** digests from Docker Hub and GitHub's registry, package hashes from PyPI and pytorch.org, all read on 26 Dec 2026; uv's own hash was checked against PyPI's.

**Domain:** the official image only. The Dockerfiles under `calibration/` are optional tools and aren't pinned. The image-pin test reads the Dockerfile; `cloudbuild.yaml` and `jobs/` don't exist yet,
so **T0-08 has to extend it to them**, and add the Cloud Build step images to `toolchain.lock`.

**Test results** (PC, Docker 29.9.3, BuildKit 0.35.2; the author's own runs):

| Run | Result |
|---|---|
| Two builds of `222ffca`, two separate builders, fresh clones, `--no-cache`, same day | same digest, `sha256:b8b9cea9288d436149624b6dc13e6af29d4b1b2379f915e94eaab49589675376` |
| `uv lock --check` | the lock matches `pyproject.toml` |
| `tests/packaging`, on the PC and in the image | 31 passed each |
| Fleet suite, in the image | 143 passed |
| `proofs` and `infra/billing_stop`, in the build before the fix below | 246 passed |
| `calibration/tests`, in the image, **from a writable copy** | 1,795 passed, 0 failed, 58 skipped |
| `calibration/tests`, in the build before the fix, **from the read-only folder** | **8 failed**, 1,787 passed, 58 skipped |

The 58 skips need the public datasets, the simulator tools, LCM, macOS or Windows. All 8 failures are `Permission denied`: those tests write into the code folder. **T0-08 should run T1 from a writable copy.**
Same-day builds on one PC aren't P-0.8, which needs two Cloud Build runs on different days (T0-09).

**A bug found and fixed here.** The first version gave a different digest each time. Starting Python to compile the bytecode wrote `_distutils_hack`'s own bytecode file with the time of the build in it. It was the
only difference in 53,999 entries. The step now stops Python writing bytecode by itself, and compiles every file again.

**Out-of-domain inputs are refused,** in a real build: no arguments, a short commit SHA, a time that isn't the commit's, a wrong lock hash. The tests run the same check in a shell with 17 wrong values.

**Rule 7.** 43 broken copies, all caught, and every test failed on at least one: unpinned images (5), a digest, uv, Python or package version that differs (6), a missing hash, another index, torch with CUDA, no wheel for the image,
something fetched or compiled in the build (6), bytecode with times (3), labels (2), user and permissions (4), the ignore list (5), and the label check itself (8). The first try at "no wheel" broke nothing, so I redid it.

**Found outside my files, for the orchestrator: `strathe fleet` can use another run's settings.** `experiment_with_overrides` (`calibration/strathe_cli.py:281`) names its file by the time to the second. Two different experiments
started in the same second get the same file, and the second silently overwrites the first: I asked for `open_water` noise, then `typical`, and the first file said `typical`. It also makes
`test_cli_open_water_and_start_fix` and `test_cli_fleet_and_train_fleet_link_flags` fail when they run side by side: 6 of 6 tries in the image, and one of them once in a run of six test files. The full run above
didn't hit it, so T1 may fail now and then until it is fixed. Suggested fix: create the file with a unique name.

**Limitations:** no type checker is installed, because the plan doesn't name one (T0-08). `OPENBLAS_CORETYPE` isn't set: it depends on the machine series (Phase 4). The base image's own system packages have no lock of their
own; its digest fixes them. If an upstream file disappears, the image can't be rebuilt (§2c says so too).
**Depends on:** nothing. **Needed by:** T0-08.

## 2026-12-26 · Independent run of T0-19 (PR 135) at `09645cc`: passed
Clean detached worktree at exactly `09645cce093998562f16737074f3e8703667716c`, clean before and after. PC, Python 3.13.5, pytest 9.1.1, NumPy 2.5.2.
- `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped
- `python proofs/plan_manifest.py`: ok, exit 0
- `python proofs/stats_lint.py`: 176 uses in 47 files, 0 not in the baseline, exit 0

It contains `1b02235`; `REMEDIATION_PLAN.md` and `CLAUDE.md` are identical to that commit. The plan is 380,908 bytes, SHA-256
`1b0c4485fb112299d81003fca6fe818ac9545de608af7f5de82513881e58b8da`, as the review log says; I computed both from the commit.
