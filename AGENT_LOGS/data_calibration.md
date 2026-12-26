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

## 2026-12-26 · T0-17 · Plan v8.8: A-091, A-092 and the exact `nearest_rank` (branch `agent/data-t0-05`, PR 123)

`main` at 991057f is merged in, without conflicts. This also closes finding 1 on PR 123.

**Files changed**
- `proofs/nearest_rank.py`: the two constants and three functions of the new Appendix A, exactly. `proofs/plan_calcs/coverage_power.py`: the whole
  new script. `expected_output.txt` doesn't change.
- `proofs/PLAN_AMENDMENTS.md`: A-091 and A-092 in the plan's own words, and a note that these two reached the plan before this file.
- `proofs/LEDGER.md`: the plan is v8.8 (A-001 to A-092), 374,163 bytes, SHA-256 `705f5e29adc6a73f17d6d5e57b879d5d10ad9cd79674cdba6c8d6dce31277d3b`, computed
  here from the file on `main`; it agrees with the review. The P-0.2 claim is widened to what the tests now show.
- `proofs/test_p0_1.py`, `proofs/test_p0_2.py`, `proofs/test_plan_calcs.py`; this log. The tests and the script are T0-05's files, not in T0-17's own list;
  the review asked for both.

**Tests that changed meaning.** The two "known limit" tests recorded wrong answers. They now demand the right ones: `1 - 0.95` and 0.07 give the hand rank,
and 10⁴⁰⁰ is accepted. The check of five levels up to n = 5,000 in floating point is replaced by all 1,001 levels against integer arithmetic.
All 92 recorded amendments are now compared with the plan word for word. The plan's script now defines a class, which the side-by-side runner shares
between workers.

**Why the claim covers every n.** All 1,001 levels, as `p / 1000` and as `1 - (1000 - p) / 1000`, are tested to become exactly p/1000; after that only
integers and fractions are used. Not proved: that Python's own integers and `Fraction` are right.

**Figures in A-092, recounted here** (exploratory): 0 wrong of 614,614, at n = 1 to 300, 10³, 5·10³, 10⁴, 10⁵, 10⁶, 10⁷ − 1 and 10⁷, against integer arithmetic
(the plan doesn't list its larger n, so these are my choice). Largest distance from a level: 8.2·10⁻¹⁷, as the plan says. The 1,263 of 610,610 was
recounted in the second review.

**Limits**
- A `np.longdouble` wider than 64 bits can't be tested on Windows, only a stand-in. It is left for the Linux run.
- A float up to 10⁻¹² outside [0, 1] is taken as 0 or 1, as the plan says.
- A real type that is neither a rational nor has `as_integer_ratio` is compared by its 64-bit float value.

**Tests** (PC, exploratory; Python 3.13.5, NumPy 2.5.2): `python -m pytest proofs`, in two parts: 228 and 3 passed. `plan_manifest.py` and `stats_lint.py`: ok. The
whole Appendix A script, run in one piece, prints exactly `expected_output.txt`. `calibration/` is untouched, so its suite wasn't run.

**Rule 7: broken on purpose.** 34 automatic breaks of `nearest_rank.py` and 30 by hand, in copies; the unbroken copy passes. The test that compares the
code with the plan was left out for all breaks of `nearest_rank.py` but two, or it would have caught everything. Two breaks made no test fail and can't change an
answer: `:19` and `:39`, where a whole number then takes the branch for fractions, with the same result. Every test of `nearest_rank` fails for at least one break.

| Broken | First test that fails |
|---|---|
| `nearest_rank.py`: `_LEVEL_GRID = 1000 → _LEVEL_GRID = 100` | `every_three_decimal_level_is_exact[literal]` and 5 more |
| `nearest_rank.py`: `_LEVEL_GRID = 1000 → _LEVEL_GRID = 10000` | `a_level_between_the_three_decimal_ones_needs_a_fraction` |
| `nearest_rank.py`: `Fraction(1, 10**12) → Fraction(1, 10**11)` | `a_level_between_the_three_decimal_ones_needs_a_fraction` |
| `nearest_rank.py`: `Fraction(1, 10**12) → Fraction(1, 10**13)` | `a_level_between_the_three_decimal_ones_needs_a_fraction` |
| `nearest_rank.py`: `Fraction(1, 10**12) → Fraction(1, 10**17)` | `hand_computed[values1-0.9-5]` and 14 more |
| `nearest_rank.py`: `elif isinstance(q, numbers.Rational): → elif False:` | `a_level_between_the_three_decimal_ones_needs_a_fraction` and 1 more |
| `nearest_rank.py`: `if isinstance(x, numbers.Rational): return Fraction(int(x.numerator), int(x.denominator)) → if isinstance` | `values_are_ranked_exactly[fractions]` and 3 more |
| `nearest_rank.py`: `n, d = x.as_integer_ratio() → n, d = float(x).as_integer_ratio()` | `values_are_ranked_exactly[stand-in wide floats]` and 1 more |
| `nearest_rank.py`: `return Fraction(int(x)) → return Fraction(float(x))` | `values_are_ranked_exactly[int and numpy float]` and 5 more |
| `nearest_rank.py`: `keyed = sorted(((_exact_value(x), i) for i, x in enumerate(v))) → keyed = [(x, i) for i, x in sorted(enum` | `values_are_ranked_exactly[int and numpy float]` and 20 more |
| `nearest_rank.py`: `_exact_value(x), i) → _exact_value(x), -i)` | `hand_computed[values5-0.9-9]` and 17 more |
| `nearest_rank.py`: `return v[keyed[k - 1][1]] → return v[-keyed[k - 1][1]]` | `hand_computed[values3-0.5-1]` and 17 more |
| `nearest_rank.py`: `return v[keyed[k - 1][1]] → return float(v[keyed[k - 1][1]])` | `values_are_ranked_exactly[int and numpy float]` and 14 more |
| `nearest_rank.py`: `math.ceil(level * len(v)) → math.ceil(float(level) * len(v))` | `hand_computed[values14-q14-7]` and 3 more |
| `nearest_rank.py`: `math.ceil(level * len(v)) → math.floor(level * len(v))` | `hand_computed[values9-0.9-34]` and 5 more |
| `nearest_rank.py`: `math.ceil(level * len(v)) → round(level * len(v))` | `hand_computed[values9-0.9-34]` and 4 more |
| `nearest_rank.py`: `max(1, math → max(0, math` | `hand_computed[values11-0.0-1]` and 5 more |
| `nearest_rank.py`: `except (ValueError, OverflowError): → except ValueError:` | `refuses[values5-0.5-ValueError]` and 4 more |
| `nearest_rank.py`: `except (ValueError, OverflowError): → except OverflowError:` | `says_what_it_refuses[values5-0.5-non-finite value: ]` and 1 more |
| `nearest_rank.py`: `except AttributeError: → except KeyError:` | `values_are_ranked_exactly[no as_integer_ratio]` and 3 more |
| `nearest_rank.py`: `if isinstance(q, bool) or not isinstance(q, numbers.Real): → if False:` | `refuses[values13-0.5-TypeError]` and 6 more |
| `nearest_rank.py`: `_LEVEL_GRID = 1000 → _LEVEL_GRID = 1001` | `same_code_as_the_plan` |
| `nearest_rank.py`: `"q must be finite" → "q isnt finite"` | `same_code_as_the_plan` |
| `PLAN_AMENDMENTS.md`: `1,263 of 610,610 → 1,264 of 610,610` | `amendments_are_in_the_plans_own_words` |
| `PLAN_AMENDMENTS.md`: `§0, §2c, §2d, Phase 0 \| → §0, §2c, Phase 0 \|` | `amendments_are_in_the_plans_own_words` |
| `PLAN_AMENDMENTS.md`: `\| A-092 \| → \| A-093 \|` | `plan_is_complete_and_is_the_one_in_the_ledger` and 5 more |
| `LEDGER.md`: `374,163 → 371,882` | `plan_is_complete_and_is_the_one_in_the_ledger` and 4 more |
| `LEDGER.md`: `705f5e29 → b796571a` | `plan_is_complete_and_is_the_one_in_the_ledger` and 3 more |
| `test_plan_calcs.py`: `ast.ClassDef, → (removed)` | `appendix_a_prints_the_plans_numbers` |
| `coverage_power.py`: `_LEVEL_GRID = 1000 → _LEVEL_GRID = 999` | `committed_script_is_appendix_a` and 1 more |
| `nearest_rank.py`: `L41 isinstance(q, numbers.Rational) → True` | `hand_computed[values0-0.0-5]` and 21 more |
| `nearest_rank.py`: `L37 isinstance(q, bool) or not isinstance(q, numbers.Real) → True` | `every_three_decimal_level_is_exact[fraction]` and 5 more |
