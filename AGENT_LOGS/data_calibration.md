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

## 2026-12-26 · T0-05 · Review findings on PR 123 (branch `agent/data-t0-05`)

**Files changed.** `proofs/stats_lint.py`, `proofs/plan_manifest.py`, `proofs/nearest_rank.py` (its description only), `proofs/LEDGER.md`,
`proofs/test_p0_1.py`, `proofs/test_p0_2.py`, `proofs/test_plan_calcs.py`, `proofs/plan_calcs/expected_output.txt` (new), this log.

**Findings** (numbers from `AGENT_LOGS/review.md`)
1. **`nearest_rank`: not fixed, waits for the owner.** The code is the plan's. My own count, with integer arithmetic, agrees with the review's:
   1,263 wrong ranks in 610,610 cases. The ledger's claim now covers only the five plan levels, written as such, with 1 to 5,000 values,
   and says that other levels can be wrong without a warning. Tests record `1 - 0.95` and `10**400` as known limits.
2. **Lint.** Now seen: star imports, `getattr` and `__import__`/`import_module` with a plain string, submodules such as `numpy.ma`, `n = numpy`,
   `.median` and `.quantile` read without a call, and their names as strings in `.agg()`, `.aggregate()`, `.apply()`, `.transform()` and
   `.pivot_table()`. What it can't see is listed in the ledger, with a test. Strathe's code: still 176 uses in 47 files, so
   `lint_baseline.txt` is unchanged. One existing expectation was tightened: `row.median` used to be ignored and is now reported.
3. **Figures.** The whole output (97 lines) is compared line by line, in order. I read the expected file against every "# expected"
   comment in Appendix A, and the script run whole prints exactly the same file. Not compared: two rounding-noise figures, which the
   script itself asserts are below 1e-12, and the way NumPy numbers are written.
4. **Byte count:** checked along with the hash.
5. **Rule 7:** below.
6. **T0-17:** waits for PR 127 to be on `main`.

**Tests** (PC, exploratory; Python 3.13.5, NumPy 2.5.2, SciPy 1.18.1): `python -m pytest proofs`: 136 passed.
`python proofs/stats_lint.py`: ok. `python proofs/plan_manifest.py`: ok.

**Rule 7: broken on purpose.** As for T0-03: conditions forced true and false, parts dropped, reports skipped, one at a time, in copies.
`stats_lint.py` 101 breaks, `plan_manifest.py` 40, `nearest_rank.py` 19. Three made no test fail, because they can't change a result
(`stats_lint.py:77`, and `:84` twice: a name such as `numpy.None` is never banned). A fourth (`:65`, `from .numpy import median`) was a gap and
has a test now. Every test fails for at least one break, counting these made by hand:

| Broken by hand | What fails |
|---|---|
| Appendix A script: labels 48 and 50 swapped | line 4, `M_family=  50  first=449  sustained=474` |
| Appendix A script: `13: 0.37` printed for `3: 0.37` | line 77 |
| Appendix A script: a line printed twice | one line too many |
| Appendix A script: a 0.05 changed to 0.06 | `test_committed_script_is_appendix_a` |
| `test_plan_calcs.py`: more, or no, figures treated as noise | `test_only_rounding_noise_is_ignored` |
| `plan_manifest.py`: headings not checked | `test_a_missing_heading_is_found`, all 25, and 2 more |
| `plan_manifest.py`: CRLF not converted | `test_line_ends_dont_change_the_hash` and 6 more |
| `nearest_rank.py`: `None` let through | `test_refuses[values12-0.5-TypeError]`, `test_same_code_as_the_plan` |
| `nearest_rank.py`: `q = float(q)` first | `test_refuses[values13-0.5-TypeError]` and 4 more |
| `stats_lint.py`: relative imports not skipped | `test_lint_finds[from .numpy import median...]` |

| Broken in `proofs/stats_lint.py` | First test that fails |
|---|---|
| `L94 isinstance(target, ast.Name) → False` | `lint_finds[import numpy as np\\nf = np.median\\nf(x)-want28]` and 2 more |
| `L81 _string(node, 0) or '' → drop1` | `lint_finds[import_module()\\n__import__()\\n__import__(3)\\nimport_module(3)\\ngetattr(np)\\` and 2 more |
| `L82 called == 'import_module' → False` | `lint_finds[from importlib import import_module\\nimport_module('numpy.ma').median(x)-want24]` and 1 more |
| `L81 _string(node, 0) or '' → drop0` | `lint_finds[__import__('numpy').median(x)-want21]` and 1 more |
| `L70 a.asname or a.name → drop1` | `lint_finds[from numpy.ma import median\\nmedian(x)-want26]` and 1 more |
| `L67 a.name == '*' → False` | `lint_finds[from numpy import *\\nmedian(x)-want15]` and 1 more |
| `L177 new → True` | `baseline_mode_fails_only_on_new_calls` and 1 more |
| `L119 getattr(node.func, 'id', None) == 'getattr' and _string(node, 1) in METHODS → drop0` | `lint_finds[hasattr(df, 'median')-want34]` and 1 more |
| `L111 isinstance(node, (ast.Name, ast.Attribute)) and (not isinstance(node.ctx, ast.Load)) → False` | `lint_finds[import numpy as np\\nf = np.median-want8]` and 1 more |
| `L84 called == 'getattr' and _string(node, 1) and resolve(node.args[0]) → False` | `lint_finds[import numpy as np\\ngetattr(np, 'median')(x)-want19]` |
| `L70 a.asname or a.name → drop0` | `lint_finds[from numpy import median as mid\\nmid(x)-want7]` |
| `L64 a.asname → True` | `lint_finds[import numpy.ma\\nnumpy.median(x)-want31]` |
| `L64 a.asname → False` | `lint_finds[import numpy.ma as ma\\nma.median(x)-want30]` |
| `L41 raise ValueError(f'stats_scope.txt: nothing matches {line!r}') → pass` | `scope_refuses_a_path_that_matches_nothing` |
| `L39 p.is_file() → nofilter` | `a_folder_in_scope_isnt_a_file` |
| `L119 getattr(node.func, 'id', None) == 'getattr' and _string(node, 1) in METHODS → False` | `lint_finds[getattr(df, 'quantile')(0.9)-want40]` |
| `L42 line.startswith('!') → False` | `only_this_file_is_exempt` |
| `L121 isinstance(node.func, ast.Attribute) and node.func.attr in BY_NAME → drop1` | `lint_finds[df.agg('mean'); df.rename('median'); print('median')-want47]` |
| `L124 method in given → True` | `known_limit_the_lint_cant_see[how = 'median'\\ndf.agg(how)]` and 5 more |
| `L116 isinstance(node, ast.Attribute) and node.attr in METHODS → False` | `lint_finds[df.groupby('a').b.median()-want12]` and 4 more |
| `L119 getattr(node.func, 'id', None) == 'getattr' and _string(node, 1) in METHODS → drop1` | `known_limit_the_lint_cant_see[import numpy as np\\ngetattr(np, name)(x)]` and 2 more |
| `L64 a.asname or a.name.split('.')[0] → drop1` | `lint_finds[import numpy\\nnumpy.median(x)-want6]` and 1 more |
| `L64 a.asname or a.name.split('.')[0] → drop0` | `lint_finds[def f():\\n    import numpy as np\\n    return np.median(x)-want13]` and 7 more |
| `L116 isinstance(node, ast.Attribute) and node.attr in METHODS → drop1` | `lint_finds[import numpy as np\\nnp.mean(x); np.sort(x); summary['median']; row.mean-want14]` |
| `L79 isinstance(node.func, ast.Attribute) → True` | `known_limit_the_lint_cant_see[eval('np.median(x)')]` and 6 more |
| `L92 isinstance(node, ast.Assign) and resolve(node.value) → drop0` | `lint_finds[# np.median(x)\\ns = 'np.median(x)'-want48]` |

| Broken in `proofs/plan_manifest.py` | First test that fails |
|---|---|
| `L54 m → True` | `a_missing_heading_is_found[## Appendix A: ]` and 2 more |
| `L79 out.append(f'the ledger names plan {ledger_plan_hash(ledger)}, the plan is {sha256(plan)}') → pass` | `a_wrong_or_missing_size_or_hash_is_found` and 1 more |
| `L90 out.append('amendment numbers have a gap') → pass` | `amendments_run_from_001_to_090_and_a_lost_or_repeated_one_is_found` |
| `L36 b >= 0 → True` | `section` |
| `L81 ledger_plan_size(ledger) != size → True` | `plan_is_complete_and_is_the_one_in_the_ledger` |

| Broken in `proofs/nearest_rank.py` | First test that fails |
|---|---|
| `L24 isinstance(x, bool) or not isinstance(x, numbers.Real) → drop1` | `refuses[123-0.5-TypeError]` and 2 more |
| `L19 raise ValueError('q must satisfy 0 <= q <= 1') → pass` | `refuses[values1-1.5-ValueError]` and 1 more |
| `L24 isinstance(x, bool) or not isinstance(x, numbers.Real) → drop0` | `refuses[values8-0.5-TypeError]` |
| `L22 raise ValueError('empty input') → pass` | `refuses[values0-0.5-ValueError]` |
| `L17 raise TypeError('q must be a real number') → pass` | `refuses[values14-True-TypeError]` |
| `L26 not math.isfinite(float(x)) → False` | `known_limit_an_int_too_large_for_a_float_is_an_overflow_error` and 4 more |
| `L26 not math.isfinite(float(x)) → True` | `against_an_exact_integer_reference` and 21 more |
| `L16 isinstance(q, bool) or not isinstance(q, numbers.Real) → True` | `refuses[values3-nan-ValueError]` |

## 2026-12-26 · T0-05 · Third review of PR 123 (branch `agent/data-t0-05`)

**Files changed.** `proofs/stats_lint.py`, `proofs/test_p0_2.py`, `proofs/LEDGER.md` (P-0.2, limits of the lint), this log.
`lint_baseline.txt` is unchanged: 176 uses in 47 files, 0 new.

**Findings** (numbers from `AGENT_LOGS/review.md`, head a974db0)
1. **`nearest_rank`:** not touched. It waits for PR 127 (T0-17).
2. **A reused name hid a call:** a name now keeps every meaning it is given in the file, and a use is reported if any is banned.
3. **Ways it couldn't see:** any attribute that is read and has a banned function's name is now reported, whatever it is read from. That
   covers the annotated, walrus, unpacked and default-argument cases without following each. `methodcaller`, `attrgetter`,
   `vars(x)[...]`, `x.__dict__[...]` and `crosstab` with a plain string are found too. **Listed as not seen,** in the docstring and the
   ledger, each with a test: `df.describe()` (Strathe has many `describe` functions of its own), `statistics.median_low`,
   `scipy.stats.iqr`, `vars(np).get(...)`, `globals()[...]`, `df.eval`, `exec`.
4. **Conflict with PR 124:** after 123 merges, I merge `main` into 124.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest proofs`: 178 passed. `python proofs/stats_lint.py`: ok.

**Rule 7: broken on purpose.** 96 automatic breaks of `stats_lint.py` and 25 by hand, in copies; the unbroken copy passes, and every break makes a
test fail. An earlier run of this sweep was thrown away: its unbroken copy failed too, because files were missing. The table covers the
98 cases of the two tests of what the lint finds and doesn't. `nearest_rank.py` and `plan_manifest.py` are unchanged, so their table above stands.

| Broken in `proofs/stats_lint.py` | First test that fails |
|---|---|
| `"getattr": 1, → (removed)` | `lint_finds[getattr(df, 'quantile')(0.9)-want43]` and 1 more |
| `"getattr": 1 → "getattr": 0` | `lint_finds[getattr(df, 'quantile')(0.9)-want43]` and 1 more |
| `"attrgetter": 0, → (removed)` | `lint_finds[operator.attrgetter('percentile')(np)-want77]` and 1 more |
| `, "methodcaller": 0 → (removed)` | `lint_finds[import operator\\noperator.methodcaller('median')(df)-want75]` and 1 more |
| `, "crosstab"} → }` | `lint_finds[pd.crosstab(a, b, v, aggfunc='median')-want51]` and 1 more |
| `"pivot_table", → (removed)` | `lint_finds[df.pivot_table(aggfunc='median')-want49]` |
| `.split(".")[-1] # attr → # attr` | `lint_finds[attrgetter('ma.median')(np)-want78]` |
| `".".join(parts[:1] + parts[1:][-1:]) → parts[0]` | `lint_finds[import numpy as np\\nf = np.median\\nf(x)-want28]` and 2 more |
| `names.setdefault(name, set()).add(full) → names[name] = {full}` | `lint_finds[import numpy as np\\nnp.percentile(x, 5)\\ndef f():\\n    import math` and 4 more |
| `names.setdefault(name, set()).add(full) → names.setdefault(name, {full})` | `lint_finds[from math import floor as m\\ndef f():\\n    from numpy import median` and 2 more |
| `ast.Attribute, ast.Subscript)) and → ast.Attribute)) and` | `lint_finds[vars(np)['mean'](x); vars(np)[name]; vars(np)['median'] = 1; row['med` |
| `looked_up in NAMES → looked_up in METHODS` | `lint_finds[import numpy\\nn: object = numpy\\nn.percentile(x, 5)-want62]` and 13 more |
| `METHODS = {"quantile", "median"} → METHODS = {"median"}` | `lint_finds[g.transform(func='quantile')-want48]` and 1 more |
| `METHODS = {"quantile", "median"} → METHODS = {"quantile"}` | `lint_finds[df.agg('median')-want46]` and 3 more |
| `min(filter(is_banned, resolve(node)), default=None) → next(iter(resolve(node)), None)` | `lint_finds[import numpy as np\\nnp.quantile(x, 0.5)-want0]` and 47 more |
| `_called(node.value) == "vars" or → (removed)` | `lint_finds[vars(np)['percentile'](x, 5)-want80]` |
| ` or getattr(node.value, "attr", None) == "__dict__" → (removed)` | `lint_finds[np.__dict__['median'](x)-want81]` |
| `getattr(node.func, "attr", getattr(node.func, "id", None)) → getattr(node.func, "attr", None)` | `lint_finds[import numpy as np\\ngetattr(np, 'median')(x)-want19]` and 9 more |
| `getattr(node.func, "attr", getattr(node.func, "id", None)) → getattr(node.func, "id", None)` | `lint_finds[import importlib\\nimportlib.import_module('numpy').median(x)-want23]` and 7 more |
| `"percentile" → "xpercentile"` | `lint_finds[import numpy as np\\nnp.percentile(x, 0.5)-want1]` and 11 more |
| `"nanquantile" → "xnanquantile"` | `lint_finds[import numpy as np\\nnp.nanquantile(x, 0.5)-want3]` and 1 more |
| `"nanpercentile" → "xnanpercentile"` | `lint_finds[import numpy as np\\nnp.nanpercentile(x, 0.5)-want4]` and 1 more |
| `"nanmedian" → "xnanmedian"` | `lint_finds[import numpy as np\\nnp.nanmedian(x, 0.5)-want5]` and 3 more |
| `"statistics.median", → (removed)` | `lint_finds[import statistics\\nstatistics.median(x)-want9]` and 1 more |
| `, "statistics.quantiles" → (removed)` | `lint_finds[from statistics import quantiles\\nquantiles(x)-want10]` and 2 more |
| `L69 isinstance(node, ast.Subscript) → True` | `known_limit_the_lint_cant_see[df.describe()]` and 29 more |
