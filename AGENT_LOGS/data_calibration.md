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

## 2026-12-26 · Handoff to the orchestrator · Tether investigation (PRE-2)

**Ask.** Create a task and assign an owner. There is none in `AGENT_TASKS.yaml`. Suggested: physics-engineer, whose role covers
energy and passivity proofs. This doesn't block T0-05 or T0-03.

**Status.** PRE-2 is `PENDING`, with a note in `proofs/LEDGER.md` that the claim isn't supported as worded (`a909b61`).

**Evidence** (PC, local and exploratory: not citable in the ledger, rule 9)

| `prove_tether.py` | Committed: seed 11, 300 cases | New: seed 0, 400 cases |
|---|---|---|
| Blew up / pushed / past reach | 0 / 0 / 0 | 0 / 0 / 0 |
| Worst solver error bound | 5.2 µm | 2.0 m |
| Energy rise over 1% | 1 (2.1%) | 4 (worst 12.6%) |
| Halving the step moves the end by over 5% | 12 | 15 (worst 88%) |

- The committed file doesn't record its seed. Seed 11 was found by matching all 300 vehicle masses.
- Seed 0 cases 170, 96 and 278 gave the same results when rerun.
- Eight seed 11 cases were rerun: six match the committed file closely, 73 and 260 don't (case 260's energy rise is now 2.8%, not
  2.1%). The cause isn't known.

**Questions, in priority order**
1. **Does the solver fail to converge in case 170?** 1.0 m cable, 1,013 kg glider, rigid anchor, 18 segments. The bound is larger
   than the cable, so it says nothing about the real error. The Newton loop at `calibration/tether.py:188` stops after 60 passes
   without a warning; whether case 170 hits that limit hasn't been checked. Case 96 (1.8 mm) is also a short, stiff cable with a
   heavy vehicle.
2. **Where does the extra energy come from?** Cases 278 (12.6%), 176 (3.4%), 154 (2.9%) and 275 (1.3%): vehicles under 10 kg on 37
   to 122 m cables. `TETHER.md` blames the vehicle's own time-stepping for the earlier rise. That needs checking here, because Claim
   2 in `TETHER_MATH.md` covers only the cable.
3. **What should PRE-2 claim about step size?** `TETHER.md` already warns against trusting exact paths after hard snatches, so
   "changes little" is too strong.

**Done when**
- Questions 1 and 2 have a cause, and any fix has a regression test.
- `prove_tether.py` has agreed pass limits, fails when they're broken, and records its seed.
- PRE-2, `calibration/TETHER.md` ("never more than 5 micrometres") and `PROJECT_STATUS.md` ("broke none of them") match the results.
- The evidence comes from Cloud Build, not a local run.

**To reproduce.** From `calibration/`: `python stress/prove_tether.py 400 0`, or `300 11` for the committed set. The 400-case run took
55 minutes on the PC. It overwrites the tracked `stress/results_tether.csv`, so use a copy of the folder. For one case, call
`run((170, 0, None))`; cases 170, 96 and 278 took 41 seconds together.
