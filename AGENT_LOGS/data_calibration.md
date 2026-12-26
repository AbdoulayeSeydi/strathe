# data_calibration log

Implementation packages, newest last: date, task ID, files changed, problem, tests added, test results (summary lines), limitations, dependencies, plan references.

## 2026-12-25 · T0-05 · Repository proofs (branch `agent/data-t0-05`)

**Problem.** The plan's claims had no ledger, amendment record or checks: nothing noticed a plan cut short or edited, there was no
single quantile function, and nothing stopped new `np.median`-style calls (plan §0, Phase 0 step 4, A-014, A-040, A-087).

**Files changed** (all new, except this log)
- `proofs/LEDGER.md`: document hashes (plan v8.7, and the audit held by the owner), P-0.1, P-0.2, CALC-1 (Appendix A), and the two
  older proofs, PRE-1 (payload) and PRE-2 (tether). Every entry is `PENDING`: local runs are never cited (rule 9).
- `proofs/PLAN_AMENDMENTS.md`: A-001 to A-090, from the plan's §15.
- `proofs/plan_manifest.py`: P-0.1's checker.
- `proofs/nearest_rank.py`: the one quantile function, the same code as Appendix A.
- `proofs/stats_lint.py`, `stats_scope.txt`, `lint_baseline.txt`: the banned-call rule in baseline mode.
- `proofs/plan_calcs/coverage_power.py`: Appendix A, word for word.
- `proofs/conftest.py` (the `proof` marker), `proofs/test_p0_1.py`, `proofs/test_p0_2.py`, `proofs/test_plan_calcs.py`.

**Tests** (PC, exploratory; Python 3.13.5, NumPy 2.5.2, SciPy 1.18.1)
- `python -m pytest proofs/test_p0_1.py proofs/test_p0_2.py`: 86 passed in 5.58s
- `python -m pytest proofs/test_plan_calcs.py`: 2 passed in 30.34s. The whole script alone takes 2 min 18 s; the test runs its
  independent parts side by side.
- `python proofs/stats_lint.py`: ok: 176 uses in 47 files, 0 not in the baseline
- `calibration/` is untouched, so its suite wasn't run.

**For the reviewer to check or decide**
1. **Paths.** The task lists `LEDGER.md` and `scripts/appendix_a.py`; the plan names `proofs/LEDGER.md` and
   `proofs/plan_calcs/coverage_power.py`. I used the plan's, which are inside the task's `proofs/`. The registry entry needs updating.
2. **The baseline count.** The plan says 147 calls in about 45 files. The syntax tree finds 176 in 47: 155 in 40 files outside
   `calibration/tests/`, 21 in 7 test files. I don't know how the 147 was counted.
3. **Scope is broad:** all of `calibration/`, `proofs/`, `scripts/` and `strathe.py`, so new modules are covered from their first
   commit. The plan's wording ("the modules that compute reported statistics") would allow a narrower list.
4. **`nearest_rank` and float levels.** Exact at the plan's levels (0.05, 0.50, 0.90, 0.95, 0.99) for every n up to 5,000. A few
   others (0.07, 0.14, 0.28, 0.55, ...) can land one rank high when q·n should be a whole number. The plan's code is frozen, so I kept
   it, tested the limit and noted it in the ledger. Fixing it needs an amendment.

**Limitations**
- The amendments' "Claims" column holds only the P-checks named in the plan's own entries, and A-001 to A-083 have no individual
  dates in the plan.
- The lint can't see names given as strings, such as `df.agg("median")`.
- PRE-2's script prints counts and never fails by itself; it needs acceptance limits before it can pass anything.
- On this PC, pytest can't open its default temp folder (`%TEMP%\pytest-of-aseyd`, access denied). Use `--basetemp <folder>`.

**Dependencies on other agents**
- **platform, T0-06:** ruff's `banned-api` setting belongs in `pyproject.toml`. `stats_lint.py` already covers the same names plus the
  pandas methods ruff can't see. Hypothesis isn't installed yet, so these tests use fixed seeds. The `proof` marker can move there too.
- **platform, T0-08:** `strathe-t1` should run `pytest proofs` and `python proofs/stats_lint.py`.
- **All agents:** a new banned call fails the lint. Calibration code can't import `proofs/` until packaging decides where
  `nearest_rank` lives.

**Plan references.** §0, §16, Phase 0 step 4, Appendix A; P-0.1, P-0.2; A-014, A-033, A-036, A-040, A-087.
