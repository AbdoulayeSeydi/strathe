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

## 2026-12-26 · T0-03 · Review findings on PR 124 (branch `agent/data-t0-03`)

**Files changed.** `data_registry/schema/` (three schemas and a README) → `data_registry/schema.json`; `scripts/registry_check.py`;
`tests/registry/test_registry_check.py`; this log.

**Findings** (numbers from `AGENT_LOGS/review.md`)
1. **Partner `CLEARED`:** always refused, until the record can hold the evidence.
2. **One raw file, one role:** refused if sessions cut from one raw file have different roles, `unassigned` included.
3. **Sealed sessions:** no use at all, or scored exactly once (with the ingestion that needs). Anything else is refused.
4. **`used_in_development: false`:** refused if the vehicle has a use that the frozen procedure doesn't explain. Partner sources too. *To check:*
   P-5.6 calibrates each vehicle in V on its unsealed sessions, so "was ever fitted" would exclude every vehicle tested. The frozen
   uses are fit and score on `proper_training`, score on `conformal_calibration` and `sealed`, and ingestion on all three. Every
   other use counts as development, as do an incomplete history and a use that no session accounts for.
5. **Sessions and gates:** a repeated `session_id` and a use missing from the source's history are refused. G4 on needs channels, G6 on
   needs sessions that all have a role, G7 needs a converted file. (G4 and G6 follow the plan's gate table; the finding named G7.)
6. **Unexpected files:** anything but `schema.json`, a `.yaml` or `.yml` record in `sources/` or `vehicles/`, and what is in `listings/` and
   `deletions/` is refused. The contents of those two folders aren't checked.
7. **One `schema.json`,** by `kind`. The three schemas are unchanged (compared with commit 7276c52 as data).
8. **Values:** dates and times that don't exist or are in the future, `start_time` that isn't ISO 8601 or `unknown`, infinite and NaN rates, and a
   licence, confirmation or private-record hash equal to any data file's in the registry are refused.
9. **Rule 7:** the table below. The merge of `main` waits for PR 123.

**Also found and fixed.** An ID or hash ending in a line break, non-ASCII digits, and a file, vehicle, source or configuration listed
twice were accepted. Four tests had a memory address in their names, so the names changed on every run.

**Constant.** "In the future" means after today's date in UTC+14, the zone furthest ahead (IANA tz database, Pacific/Kiritimati). Checked
against all 598 zones in this PC's copy: the largest offset in 2026 is 14 h. **So the check depends on the clock:** a record refused as
future-dated is accepted once that day comes. Tests pass a fixed date. Nothing else depends on the time or the machine.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest tests/registry`: 201 passed. `python scripts/registry_check.py`: ok: 0 records.

**Limitations**
- The registry has no records yet, so all of this rests on made-up ones.
- A development use of the same kind as a frozen one (a second fit, say) isn't seen if no session lists it.
- The check can't tell whether a hash, licence or permission is true, or recognise a partner's name typed into another record.
- No standard JSON Schema validator is installed here, so `schema.json` has been read only by this script.

**Rule 7: broken on purpose.** Each condition was forced true and false, each part of a compound condition dropped, and each report
skipped, one at a time, in copies: 314 breaks. All 198 tests failed for at least one. The table has 83 breaks that cover them all. Three
breaks made no test fail because the committed schema gives them nothing to change (`:107` additionalProperties, `:114` twice). Two
more showed gaps, now closed by three tests, which fail when `main()` isn't called, when its exit code is dropped (`:357`), and
when every `repeat_of` is refused (`:308`).

| Broken in `scripts/registry_check.py` | First test that fails |
|---|---|
| `L324 len(rel.parts) > 1 and rel.parts[0] in NOT_RECORDS or name == SCHEMA.name → False` | `listings_and_deletions_are_not_records[deletions]` and 2 more |
| `L283 out += [(name, f'{field}: this is the hash of a data file in {data[h]}') for field, h in eviden → pass` | `a_private_record_isnt_a_data_file` and 2 more |
| `L248 out += [f'its history has {u}, which no session explains' for u in sorted(unexplained)] → pass` | `a_development_vehicle_cant_be_called_fresh[changes1-its history has fit, which no session ex` and 2 more |
| `L229 s['role'] == 'sealed' and s['uses'] and (sorted(s['uses']) not in (['score'], ['ingestion', 'sc → drop1` | `one_wrong_thing[changes54-sessions: raw file bbbbbbbbbbbb... has sessions in more than one r` and 2 more |
| `L225 s['uses'] and (not history) → drop0` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes0]` and 2 more |
| `L157 out.append('rights_status: REFUSED, but the source is still active or permitted for testing') → pass` | `one_wrong_thing[changes10-rights_status: REFUSED, but]` and 2 more |
| `L153 out += when_errors(f'use_history[{i}].date', use['date'], today) → pass` | `one_wrong_thing[changes34-use_history[0].date: '2026-02-30' isn't a real date]` and 2 more |
| `L135 raise ValueError → pass` | `one_wrong_thing[changes32-sessions[0].start_time: ]` and 2 more |
| `L98 kind and (not isinstance(value, TYPES[kind]) or (isinstance(value, bool) and kind != 'boolean') → False` | `one_wrong_thing[changes27-size_bytes: True should be integer]` and 1 more |
| `L335 isinstance(r, dict) → True` | `unusable_files_are_reported[- 1\\n-kind: should be one of]` and 1 more |
| `L333 out.append(f"{name}: can't be read: {' '.join(str(e).split())}") → pass` | `unusable_files_are_reported[a: [1-can't be read]` and 1 more |
| `L316 today or (datetime.datetime.now(datetime.timezone.utc) + LATEST_ZONE).date() → drop0` | `states_the_plan_allows[changes0]` and 1 more |
| `L309 out.append((name, f"repeat_of: no other source {r['repeat_of']}")) → pass` | `one_wrong_thing[changes23-repeat_of: no other source elsewhere]` and 1 more |
| `L306 other and s['configuration_id'] not in {c['configuration_id'] for c in other['configurations']} → drop0` | `missing_vehicle_and_source` and 1 more |
| `L229 s['role'] == 'sealed' and s['uses'] and (sorted(s['uses']) not in (['score'], ['ingestion', 'sc → drop2` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes2]` and 1 more |
| `L213 out.append(f'files[{i}].raw_sha256: a converted file must name a raw file of this record') → pass` | `one_wrong_thing[changes18-files[1].raw_sha256: a converted file must name]` and 1 more |
| `L203 gate >= 7 and (not any((f['form'] == 'converted' for f in r.get('files', [])))) → drop0` | `one_wrong_thing[changes14-gate: G5 needs its files]` and 1 more |
| `L202 out.append(f"gate: {r['gate']} needs its sessions listed, each with a role") → pass` | `one_wrong_thing[changes51-gate: G6 needs its sessions]` and 1 more |
| `L197 out.append(f"gate: {r['gate']} needs its channels listed") → pass` | `one_wrong_thing[changes49-gate: G5 needs its channels]` and 1 more |
| `L189 out += [f"permissions.{k}: CLEARED needs 'allowed', not {v!r}" for k, v in r['permissions'].ite → pass` | `one_wrong_thing[changes3-permissions.commercial_use: CLEARED needs]` and 1 more |
| `L155 out.append(f"rights_status: CLEARED, but licence_scope {r['licence_scope']} doesn't cover the d → pass` | `one_wrong_thing[changes0-rights_status: CLEARED, but licence_scope none]` and 1 more |
| `L138 clock → False` | `one_wrong_thing[changes36-sessions[0].start_time: ]` and 1 more |
| `L117 out.append(f"{where}: {value!r} isn't a finite number") → pass` | `one_wrong_thing[changes40-channels[0].rate_hz: inf isn't a finite number]` and 1 more |
| `L93 value is None or (isinstance(value, str) and (not value.strip())) → drop1` | `one_wrong_thing[changes43-title: blank]` |
| `L83 'items' in schema → False` | `schema_with_a_keyword_the_checker_ignores_is_refused` |
| `L61 r[0] != 'tag:yaml.org,2002:timestamp' → nofilter` | `unquoted_dates_are_accepted` |
| `L354 found → True` | `command` |
| `L346 found.append("the file must be named after the record's ID") → pass` | `an_id_is_used_once_and_names_the_file` |
| `L336 not isinstance(kind, str) or kind not in schemas → drop1` | `unusable_files_are_reported[kind: dataset\\n-kind: should be one of]` |
| `L336 not isinstance(kind, str) or kind not in schemas → drop0` | `unusable_files_are_reported[kind: [source]\\n-kind: should be one of]` |
| `L324 len(rel.parts) > 1 and rel.parts[0] in NOT_RECORDS → drop0` | `an_unexpected_file_is_refused[listings]` |
| `L307 out.append((name, f"sessions[{i}].configuration_id: vehicle {s['vehicle_id']} has no {s['config → pass` | `one_wrong_thing[changes22-sessions[0].configuration_id: vehicle rov_one has no loaded]` |
| `L303 out.append((name, f"vehicle_ids: vehicle {v} doesn't list source {r['source_id']}")) → pass` | `links_between_records` |
| `L295 v == r['vehicle_id'] or get('vehicle', v) is None → drop1` | `links_hold_both_ways` |
| `L295 v == r['vehicle_id'] or get('vehicle', v) is None → True` | `a_vehicle_lists_a_thing_once[changes2-possible_same_as: rov_two is listed twice]` |
| `L291 other and (not r['used_in_development']) → drop0` | `a_missing_source_is_reported_for_a_fresh_vehicle` |
| `L250 s['vehicle_id'] == vehicle_id → True` | `another_vehicles_development_session_doesnt_count` |
| `L228 out.append(f"sessions[{i}].uses: {', '.join(sorted(set(s['uses']) - history))} isn't in the sou → pass` | `one_wrong_thing[changes60-sessions[0].uses: score isn't in the source's use_history]` |
| `L226 out.append(f"sessions[{i}].uses: this session was used, but the source's record says otherwise" → pass` | `one_wrong_thing[changes17-sessions[0].uses: this session was used]` |
| `L224 out.append(f'sessions[{i}].raw_sha256: not a raw file of this record') → pass` | `one_wrong_thing[changes21-sessions[0].raw_sha256: not a raw file]` |
| `L215 out.append(f'files[{i}].raw_sha256: only a converted file has one') → pass` | `one_wrong_thing[changes20-files[0].raw_sha256: only a converted file]` |
| `L209 out += repeat_errors('sessions', [s['session_id'] for s in sessions]) → pass` | `one_wrong_thing[changes68-sessions: s1 is listed twice]` |
| `L208 out += repeat_errors('files', [f['sha256'] for f in files]) → pass` | `one_wrong_thing[changes67-files: ccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc` |
| `L206 out.append(f"state_reason: missing, and the state is {r['state']}") → pass` | `one_wrong_thing[changes12-state_reason: missing]` |
| `L204 out.append(f"gate: {r['gate']} needs a converted file") → pass` | `one_wrong_thing[changes53-gate: G7 needs a converted file]` |
| `L199 out.append(f"gate: {r['gate']} needs a use_class") → pass` | `one_wrong_thing[changes13-gate: G5 needs a use_class]` |
| `L193 out.append(f"gate: a BLOCKED_RIGHTS source can't be past G1, but it is at {r['gate']}") → pass` | `one_wrong_thing[changes8-gate: a BLOCKED_RIGHTS source]` |
| `L192 gate >= 2 and r['state'] == 'BLOCKED_RIGHTS' → drop0` | `states_the_plan_allows[changes6]` |
| `L191 out.append(f"gate: {r['gate']} needs G2, and licence_scope {r['licence_scope']} fails it") → pass` | `one_wrong_thing[changes7-gate: G5 needs G2]` |
| `L188 out.append('licence.attribution: CLEARED needs the attribution wording') → pass` | `one_wrong_thing[changes6-licence.attribution: CLEARED needs]` |
| `L186 out.append("licence.text_sha256: CLEARED needs the saved licence text or the owner's confirmati → pass` | `one_wrong_thing[changes5-licence.text_sha256: CLEARED needs]` |
| `L185 not confirmed and 'text_sha256' not in licence → drop0` | `states_the_plan_allows[changes8]` |
| `L184 out.append("rights_status: CLEARED with scope declared_on_dataset needs the owner's written con → pass` | `one_wrong_thing[changes2-rights_status: CLEARED with scope declared_on_dataset]` |
| `L181 r['rights_status'] == 'CLEARED' → True` | `states_the_plan_allows[changes1]` |
| `L180 out += repeat_errors('vehicle_ids', r['vehicle_ids']) → pass` | `one_wrong_thing[changes66-vehicle_ids: rov_one is listed twice]` |
| `L179 out += when_errors('licence.owner_confirmation.date', licence['owner_confirmation']['date'], to → pass` | `one_wrong_thing[changes33-licence.owner_confirmation.date: '2026-04-31']` |
| `L162 r['use_history'] or not r['use_history_complete'] → drop0` | `one_wrong_thing[changes16-confirmatory_eligible: needs]` |
| `L161 out.append('internal_testing: data without a licence may be tested on only if already held (A-0 → pass` | `one_wrong_thing[changes9-internal_testing: data without a licence]` |
| `L160 testing and r['licence_scope'] in ('none', 'code_only') and (not r['held']) → drop1` | `states_the_plan_allows[changes5]` |
| `L160 testing and r['licence_scope'] in ('none', 'code_only') and (not r['held']) → drop0` | `states_the_plan_allows[changes4]` |
| `L159 out.append("internal_testing: a WITHDRAWN source can't be used") → pass` | `one_wrong_thing[changes11-internal_testing: a WITHDRAWN source]` |
| `L158 r['state'] == 'WITHDRAWN' and testing → drop1` | `states_the_plan_allows[changes13]` |
| `L119 out.append(f"{where}: {value!r} is below {schema['minimum']}") → pass` | `one_wrong_thing[changes26-size_bytes: -1 is below 0]` |
| `L116 isinstance(value, float) and (not math.isfinite(value)) → drop1` | `states_the_plan_allows[changes9]` |
| `L111 out.append(f"{where}: needs at least {schema['minItems']}") → pass` | `one_wrong_thing[changes44-use_class: needs at least 1]` |
| `L246 source['use_history_complete'] → True` | `a_development_vehicle_cant_be_called_fresh[changes3-its use history may be incomplete]` |
| `L108 out.append(f'{here}{k}: not a field of this record') → pass` | `one_wrong_thing[changes28-licnce: not a field]` and 7 more |
| `L103 out += [f'{here}{k}: missing' for k in schema['required'] if k not in value] → pass` | `blank_rights_status_or_scope_is_rejected[GONE-partner-licence_scope]` and 6 more |
| `L170 out.append("rights_status: a partner can't be CLEARED until its record can hold the evidence (a → pass` | `a_partner_cant_be_cleared_without_evidence[allowed-declared_on_dataset]` and 5 more |
| `L327 out.append(f'{name}: unexpected file: a record is a .yaml file') → pass` | `an_unexpected_file_is_refused[b.md]` and 5 more |
| `L230 out.append(f'sessions[{i}].uses: a sealed session may only be scored, once, and ingested for th → pass` | `one_wrong_thing[changes55-sessions[0].uses: a sealed session may only be scored]` and 4 more |
| `L115 out.append(f"{where}: {value!r} doesn't match {schema['pattern']}") → pass` | `a_partner_id_needs_the_partner_schema` and 4 more |
| `L251 out += [f"session {s['session_id']} ({s['role']}) was used for {u}" for u in sorted(set(s['uses → pass` | `a_development_vehicle_cant_be_called_fresh[changes0-session s1 (development) was used for fi` and 3 more |
| `L177 out += when_errors('licence.read_on', licence['read_on'], today) → pass` | `one_wrong_thing[changes29-licence.read_on: '2026-13-45' isn't a real date]` and 3 more |
| `L190 gate >= 2 and (not covers_data(r)) → drop0` | `states_the_plan_allows[changes2]` |
| `L142 day > today → False` | `one_wrong_thing[changes65-sessions[0].start_time: '2099-01-01T00:00Z' is in the future]` |
| `L95 'enum' in schema and value not in schema['enum'] → False` | `blank_rights_status_or_scope_is_rejected['TBD'-partner-licence_scope]` and 15 more |
| `L344 found.append(f'a {kind} record belongs in {FOLDER[kind]}/') → pass` | `a_record_belongs_in_its_folder[-partner]` and 14 more |
| `L246 source['use_history_complete'] → False` | `a_fresh_vehicle_may_be_tested_with_the_frozen_procedure[changes1]` |
| `L329 count += 1 → pass` | `good_records_pass` |
| `L287 other is None → False` | `blank_rights_status_or_scope_is_rejected['   '-source-licence_scope]` and 5 more |
| `L169 r['rights_status'] == 'CLEARED' → True` | `a_record_belongs_in_its_folder[sources-partner]` and 2 more |
| `L178 'owner_confirmation' in licence → True` | `a_vehicle_lists_a_thing_once[changes0-source_ids: lake_rov is listed twice]` and 11 more |

## 2026-12-26 · T0-03 · Third review of PR 124 (branch `agent/data-t0-03`)

**Files changed.** `data_registry/schema.json` (one new optional field), `scripts/registry_check.py`, `tests/registry/test_registry_check.py`, this log.

**Findings** (numbers from `AGENT_LOGS/review.md`, head c68582a)
1. **Uses a role doesn't allow:** refused for `conformal_calibration` and `proper_training` too, from `FROZEN_USES`. A source with sealed or
   calibration sessions also needs a complete history that its sessions explain; otherwise the use could be hidden there.
2. **`repeat_of`:** sources joined by it, in either direction and through chains, share their uses. If one was used, or may have been, no
   other is eligible or has sealed or calibration sessions. Only one of them may be split, or the same dive could train and be sealed.
   A vehicle takes on the uses of its sources' repeats.
3. **Sealing rule (§2e):** a source that is split or eligible needs at least 3 independent units, and once split at least a third of them,
   rounded up, sealed. Independence wasn't in the record, so sessions have a new field, `independent_unit` (the dive or day). Sessions
   of one unit have one role.
4. **Eligible:** needs an `ACTIVE` source that isn't `REFUSED`. A partner source can't be eligible yet: A-082 keeps its sessions out of Git,
   so its record can't show the 3 units.
5. **`possible_same_as`:** must be on both sides, and a vehicle joined to a development vehicle, through any chain, can't say
   `used_in_development: false`.
6. **Crashes:** nine kinds of bad file crashed the check, not two. Each is now reported.

**For the reviewer to check**
- "A third" is read as *at least* a third: §5a needs 20 sealed of 29 or more.
- `independent_unit` is what the author of the record says. The check can't confirm that two dives were separate, and doesn't compare it with
  `start_time`. It isn't compared between sources either.
- A repeat that nobody recorded as `repeat_of` isn't seen.
- The number of calibration and sealed sessions that §5a needs (9 and 20) isn't checked here.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest tests/registry`: 287 passed. `python scripts/registry_check.py`: ok: 0 records.
Older cases about sealed, calibration and eligible sessions used a source with one dive, which the sealing rule now refuses. They were
moved to a source with three dives, with the same uses and stricter checks (the exact list of problems). `calibration/` is untouched.

**Rule 7: broken on purpose.** 394 automatic breaks and 29 by hand, in copies; the unbroken copy passes. Each of the 287 tests fails for at
least one. Three breaks made no test fail, because the committed schema gives them nothing to change (`:125` additionalProperties, `:132` twice). Line
numbers are those of the script at this commit. The table covers the 100 cases of the new tests.

| Broken in `scripts/registry_check.py` or `schema.json` | First test that fails |
|---|---|
| `MIN_UNITS = 3 → MIN_UNITS = 2 ` | `one_wrong_thing_about_a_split[base8-changes8-sessions: 0 independent units; with` and 6 more |
| `MIN_UNITS = 3 → MIN_UNITS = 4 ` | `one_wrong_thing_about_a_split[base0-changes0-confirmatory_eligible: needs an emp` and 70 more |
| `need = -(-len(units) // 3) → need = len(units) // 3` | `a_third_of_the_dives_is_sealed[ttcs-2]` and 7 more |
| `need = -(-len(units) // 3) → need = -(-len(units) // 4)` | `a_third_of_the_dives_is_sealed[ttcs-2]` and 6 more |
| `need = -(-len(units) // 3) → need = -(-len(units) // 2)` | `one_wrong_thing_about_a_split[base11-changes11-sessions: 0 of 3 independent unit` and 49 more |
| `"proper_training": {"ingestion", "fit", "score"} → "proper_training": {"fit", "score"}` | `splits_the_plan_allows[scored]` |
| `"proper_training": {"ingestion", "fit", "score"} → "proper_training": {"ingestion", "fit"}` | `splits_the_plan_allows[scored]` |
| `"proper_training": {"ingestion", "fit", "score"} → "proper_training": {"ingestion", "score"}` | `one_wrong_thing_about_a_split[base12-changes12-sessions: 0 of 3 independent unit` and 34 more |
| `"conformal_calibration": {"ingestion", "score"} → "conformal_calibration": {"ingestion", "score", "fit"}` | `one_wrong_thing_about_a_split[base20-changes20-sessions[1].uses: a conformal_cal` and 1 more |
| `"conformal_calibration": {"ingestion", "score"} → "conformal_calibration": {"ingestion", "score", "model_` | `one_wrong_thing_about_a_split[base21-changes21-sessions[1].uses: a conformal_cal` |
| `"conformal_calibration": {"ingestion", "score"} → "conformal_calibration": {"score"}` | `splits_the_plan_allows[scored]` |
| `"conformal_calibration": {"ingestion", "score"} → "conformal_calibration": {"ingestion"}` | `splits_the_plan_allows[scored]` and 1 more |
| `FRESH = {"sealed", "conformal_calibration"} → FRESH = {"sealed"}` | `sealed_and_calibration_sessions_each_need_a_complete_history[ttc-sealing1]` |
| `FRESH = {"sealed", "conformal_calibration"} → FRESH = {"conformal_calibration"}` | `sealed_and_calibration_sessions_each_need_a_complete_history[dds-sealing0]` |
| `FRESH = {"sealed", "conformal_calibration"} → FRESH = set()` | `one_wrong_thing_about_a_split[base31-changes31-sessions: sealed or calibration s` and 13 more |
| `len({s["independent_unit"] for s in sessions if s["role"] == "sealed"}) → len([s for s in sessions if s["` | `two_sealed_sessions_of_one_dive_count_once` |
| `len(units) < MIN_UNITS → len(sessions) < MIN_UNITS` | `one_wrong_thing_about_a_split[base9-changes9-sessions: 2 independent units; with` |
| `or vehicle_id not in source["vehicle_ids"]: → :` | `a_vehicle_takes_on_the_uses_of_a_repeat[ids1-session s1 (development) was used f` |
| `out[name] \|= out[other] → out[name] = out[name] \| out[other]` | `a_repeat_shares_uses[{0: 2, 2: 1}-used-eligible]` and 4 more |
| ` for member in out[other]: out[member] = out[name] → (removed)` | `a_vehicle_that_may_be_a_development_vehicle_cant_be_called_fresh[2]` and 18 more |
| `except Exception as e: → except (yaml.YAMLError, UnicodeDecodeError) as e:` | `a_value_yaml_cant_read_is_reported[long int]` and 5 more |
| `except Exception as e: → except (yaml.YAMLError, UnicodeDecodeError, ValueError) as e:` | `a_value_yaml_cant_read_is_reported[timestamp]` and 3 more |
| `except Exception as e: → except (yaml.YAMLError, ValueError, LookupError, AttributeError) as e:` | `a_value_yaml_cant_read_is_reported[deep]` |
| `except Exception as e: → except (yaml.YAMLError, ValueError, RecursionError, AttributeError) as e:` | `a_value_yaml_cant_read_is_reported[bool]` and 1 more |
| `except Exception as e: → except (yaml.YAMLError, ValueError, RecursionError, LookupError) as e:` | `a_value_yaml_cant_read_is_reported[timestamp]` |
| `"backslashreplace" → "strict"` | `text_the_terminal_cant_show_is_escaped` |
| ` except ValueError: return "a value with a very long number" → except KeyError: return ""` | `a_number_too_long_to_write_is_reported` |
| `k = k if isinstance(k, str) else show(k) → pass` | `a_number_too_long_to_write_is_reported` |
| `"independent_unit": { → "independent_unitt": {` | `one_wrong_thing_about_a_split[base0-changes0-confirmatory_eligible: needs an emp` and 83 more |
| `L405 not p.is_dir() → nofilter` | `a_partner_cant_be_eligible_yet` and 5 more |

## 2026-12-26 · T0-03 · Fourth review of PR 124 (branch `agent/data-t0-03`)

**Files changed.** `scripts/registry_check.py`, `tests/registry/test_registry_check.py`, this log.

**Finding 1 (low), closed.** A split or eligible source is refused if one vehicle starts at the same instant in two independent units. Times
are compared exactly, after converting offsets to UTC.

**What this can't check**
- `unknown` start times, and dates with no time of day: two dives on one day are allowed.
- A time with no offset against one that has an offset. Two times with no offset are compared as written.
- Dives that overlap but start at different times: the record has no end time.

**Independent check.** The conversion to UTC agrees with Python's `datetime` on 3,000 random times with random offsets.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest tests/registry`: 306 passed. `python scripts/registry_check.py`: ok: 0 records.

**Rule 7: broken on purpose.** 48 automatic breaks of the three functions touched (`when_errors`, `instant`, `sealing_errors`) and 15 by hand, in copies.
The unbroken copy passes, and every break makes a test fail. The table covers all 19 new cases. The rest of the script is unchanged
since the sweep above, except that its line numbers have moved.

| Broken in `scripts/registry_check.py` | First test that fails |
|---|---|
| `if len(shared) > 1] → if len(shared) > 2]` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T10:00Z]` and 8 more |
| `s["vehicle_id"], instant → 0, instant` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T10:00Z]` and 10 more |
| `seconds += shift if value[-6] == "-" else -shift → seconds += shift` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T15:45+05:4` and 3 more |
| `seconds += shift if value[-6] == "-" else -shift → seconds -= shift` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T05:00-05:0` and 3 more |
| `int(offset[:2]) * 3600 → int(offset[:2]) * 60` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T05:00-05:0` and 4 more |
| `int(offset[3:]) * 60 → int(offset[3:]) * 0` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T15:45+05:4` and 1 more |
| `return bool(offset) or value.endswith("Z"), seconds → return True, seconds` | `start_times_that_differ_or_cant_be_compared[times6]` |
| `return bool(offset) or value.endswith("Z"), seconds → return bool(offset), seconds` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T10:00:00.0` and 5 more |
| `.toordinal() * 86400 → .toordinal() * 0` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T02:00+03:00-2025-12-31T23:00` and 3 more |
| `(3600, 60, 1) → (3600, 60, 0)` | `start_times_that_differ_or_cant_be_compared[times0]` and 1 more |
| `(3600, 60, 1) → (3600, 0, 1)` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T15:45+05:4` and 2 more |
| `seconds += Fraction(( → seconds += 0 * Fraction((` | `start_times_that_differ_or_cant_be_compared[times2]` and 1 more |
| `seconds += Fraction((re.search(r"\.\d+", value) or ["0"])[0]) → seconds += round(float((re.search(r"\.\d+", value) or ["` | `start_times_that_differ_or_cant_be_compared[times2]` and 1 more |
| `.add(s["independent_unit"]) out → .add(s["session_id"]) out` | `one_vehicle_cant_start_two_dives_at_once[2026-01-01T10:00Z-2026-01-01T10:00Z]` and 10 more |
| `or not found[2]: → :` | `start_times_that_differ_or_cant_be_compared[times5]` |
| `L244 "roles != {'unassigned'} and sealed < need" → drop1` | `start_times_that_differ_or_cant_be_compared[times4]` |

## 2026-12-26 · Independent run of PR 125 (T0-07) at `1788456`, for the orchestrator (branch `agent/data-run-125`)

**Result: passed.** 274 tests: 0 failed, 0 skipped, 0 warnings. Commit `1788456a3fed01fc099881a3af3ff45b3ed265b3`, in a new detached
worktree, clean before and after.

| Command | Result |
|---|---|
| `python -m pytest infra/projects -q` | 259 passed |
| `python -m pytest infra/billing_stop -q` | 15 passed |

Added flags: `-rA -p no:cacheprovider --basetemp <scratch folder>`. They change the report and where temporary files go, not which tests run.
Python 3.13.5, pytest 9.1.1, Windows 10 (10.0.19045). There is no `gcloud` on this PC.

**Domain:** the offline fakes only. This says nothing about the live project. I didn't break the code myself; the breaks are the author's.

**The 23 default services match Google's page.** The names in the table under "Services enabled by default" on
https://docs.cloud.google.com/service-usage/docs/enabled-service (last updated 10 Dec 2026, read 26 Dec 2026) and `default_services` in
`config.json` are the same set, compared by script: 23 each, none missing, extra or repeated. The page also names `compute.googleapis.com`, but only
as an example in another section, so it is rightly not in the list.

**For the orchestrator, T0-19 needs one more file:** `proofs/test_p0_1.py`. Its test of the plan's amendment table expects exactly 92 rows
(`len(plan) == 92`), so it fails once A-093 is on `main`. The task lists only `PLAN_AMENDMENTS.md` and `LEDGER.md`. I propose changing the count to
93, and the recorded range in the same file to A-001 to A-093. Both make the test stricter.

**Why this branch:** a push to PR 123 is barred, and one to PR 124 would start a check on a head that the merge of `main` replaces. This branch
has no PR and starts no check. It adds one commit to PR 124's head, so PR 124 takes it in with that merge.

## 2026-12-26 · T0-03 · `main` merged in after PR 123 (branch `agent/data-t0-03`)

`main` at `538e610` is merged into this branch. The only conflict was this log: every entry from both sides is kept
unchanged, in date order, checked by script. `schema.json`, `registry_check.py` and their tests are the same as at `2c874a6`, the head already reviewed.

**Tests** (PC, exploratory; Python 3.13.5), on the merged files: `python -m pytest tests/registry`: 306 passed. `python -m pytest proofs`, run in two parts: 231 passed
(228 + 3). `registry_check.py`: ok, 0 records. `stats_lint.py`: ok, 176 uses in 47 files, 0 new. `plan_manifest.py`: ok, plan v8.8. No new test, so nothing new to break.

**Needed before merging:** GitHub's check and an independent run of `tests/registry` on this head. GitHub's check doesn't run them.

## 2026-12-26 · T0-19 · Plan v8.10 landed; A-093, A-094 and A-095 recorded (branch `agent/data-t0-19`, PR 135)

Copied from the PR's description, as the review log asks, because PR 124 was changing this log at the time.

**Files changed.** `proofs/PLAN_AMENDMENTS.md`, `proofs/LEDGER.md`, `proofs/test_p0_1.py`. `REMEDIATION_PLAN.md` and `CLAUDE.md` came only from merging
`1b02235` (PR 134, which contains PR 131), and are identical to it.
- **Rows:** copied by script from section 15 of the plan. The Claims column comes from a rule (the P-checks the row names) that gives the same answer as all 92 earlier rows.
- **Ledger:** v8.10 (A-001 to A-095), 380,908 bytes, SHA-256 `1b0c4485fb112299d81003fca6fe818ac9545de608af7f5de82513881e58b8da`, recomputed from the committed file.
- **Test:** exactly 95 amendments, was 92. The recorded list must equal A-001 to A-095; before, extra entries were allowed.

**Tests** (PC, exploratory; Python 3.13.5): `python -m pytest proofs`, in two parts: 231 passed (228 + 3). `plan_manifest.py`: ok. `stats_lint.py`: ok, 176 uses in 47 files, 0 new.

**Rule 7: broken on purpose.** 15 damaged copies; the undamaged one passes. Where the plan was damaged, the ledger's size and hash were updated to match, so that only the amendment tests could object.

| Damage | Tests that fail |
|---|---|
| A-093, A-094 or A-095 missing from the plan only | `test_amendments_are_in_the_plans_own_words` |
| A-095 missing from the plan and the record | that one, and `test_amendments_run_from_001_to_095_and_a_lost_or_repeated_one_is_found` |
| A-093, A-094 or A-045 missing from both | those two and four more |
| A-093, A-094 or A-095 missing from the record only | those two and four more |
| A-095 recorded twice | `test_amendments_run_from_001_to_095_…` and four more |
| A-095 reworded in the record | `test_amendments_are_in_the_plans_own_words` |
| an extra A-096 in the plan and the record | both |
| the ledger's size one too high; the ledger still naming v8.8 | `test_plan_is_complete_and_is_the_one_in_the_ledger` and more |

**Scope:** the text is complete and unchanged, not that it is right.

## 2026-12-26 · Independent run of PR 137 (T0-06) at `325628f`, for the orchestrator (branch `agent/data-log`)

**Result: passed.** `python -m pytest tests/packaging -q`: 31 tests, 0 failed, 0 skipped, 0 warnings. Commit `325628fc44cd91bcdf3a871439c91a268c88b564`, the PR's
head, in a new detached worktree, clean before and after. Added flags: `-rA -p no:cacheprovider --basetemp <scratch folder>`.

Python 3.13.5, pytest 9.1.1, Windows 10 (10.0.19045). The 18 label tests ran the Dockerfile's own check in Git Bash's `sh` (bash 5.3.15), and none was skipped. On a machine
without `sh`, and on macOS, those 18 skip.

**Domain:** the packaging files read as text, and that one shell check. I didn't build the image, download anything, or check the digests against their registries.
This says nothing about whether the image builds, or builds the same twice. The image uses Python 3.14; I ran the tests on 3.13. I didn't break the code myself.

**Why this branch:** it has no PR and starts no check. My next task branch takes it in.

### PR 137: why GitHub's check failed at `325628f`, for the platform-engineer

**GitHub's check failed** in "Run regression suite": 1,170 passed, 13 skipped, then pytest itself crashed with 1,853 collected. My run above doesn't cover this: it ran `tests/packaging` only.

**Cause, reproduced on the PC with one test:** the new `pyproject.toml` at the top makes pytest take the repository as its root folder, where it used to take `calibration/`. pytest then works out each
test's path relative to `calibration/`. `calibration/tests/test_sim_docker.py::test_windows_paths_as_the_container_sees_them` leaves `os.name` set to `"posix"` until its teardown, so on Windows
pytest builds the wrong kind of path in between and stops: `ValueError: '…\calibration' is not in the subpath of '…\calibration'`.

| One test, run from `calibration/` | Result |
|---|---|
| `325628f` as it is | pytest crashes, same message as GitHub's |
| the same without `pyproject.toml` | passes |
| the same with `pyproject.toml` and `--rootdir=.` | passes |
| the same with `monkeypatch.undo()` as the test's last line | the whole file runs, no crash |

**Suggested fix:** the last one. It changes no assertion, and it works however pytest is started. The file isn't in T0-06's list, so the orchestrator has to add it. About 670 tests hadn't run when it crashed, so
the next full check may show more. PR 137 also conflicts with `main` in `AGENT_LOGS/platform.md`, since PR 125 was merged.

## 2026-12-26 · T0-23 · Fast path in GitHub's check: started, nothing built yet (branch `agent/data-t0-23`)

**Status:** no workflow or script is written. These are findings and a design, on `main` at `85b6bb0`.

**Blocker, for the orchestrator:** the specification runs `python -m pytest tests -q`, which fails on `main`. `tests/test_dynamics_regressions.py` can't import `dynamics_model` from the
repository root. With `PYTHONPATH=calibration`: 1 failed, 315 passed. The failure is `test_old_saved_dict_loads_with_defaults`, which expects a vector of 22 numbers. The file was last changed on 7 Aug 2026 and is
an old copy of `calibration/tests/test_dynamics_regressions.py`, which GitHub's check does run. I suggest deleting the old copy, once it is confirmed that the maintained one has every test. It isn't in T0-23's files, and I haven't skipped or changed it.

**Outside files the suite uses, from reading the code (not yet confirmed by the traced run):** `LIMITS.md`, `LAB_GUIDE.md`, `README.md`, `strathe.py`, `requirements.txt`, `data/`, `calibration_output*/`.
A search found no use of `infra/`, `proofs/`, `data_registry/`, `AGENT_*`, `CLAUDE.md` or the plan in `calibration/`.

**Design:**
- Jobs: selection, short tests (every PR), full suite (today's steps unchanged), and `test`, which always runs and passes only if the others passed, or if the full suite was skipped because the selection said exactly `false`. GitHub counts a skipped required check as passed, so `test` itself must never be skipped.
- Changed files: `git diff --no-renames -z HEAD^1 HEAD` on the PR's merge commit, so a rename lists the old path too. Any error, another base than `main`, or a head that doesn't match the event means the full suite.
- Pushes to `main` must not cancel each other, so only PR runs are cancelled by a newer push.

## 2026-12-26 · T0-23 · Fast path in GitHub's check: done, ready for review (branch `agent/data-t0-23`)

**What changed.** `.github/workflows/tests.yml`, `scripts/ci_select.py` (new), `tests/ci/test_ci_select.py` (new); `tests/test_dynamics_regressions.py` deleted, as the review log decided. My own comparison agrees with it: all 10 tests are in the
maintained copy with the same assertions, except the one that expects 22 parameters where the model has 50.

**What runs.**
- `short`, on every run, on Linux: `proofs`, `tests`, `infra`, `scripts/archive/test_archive_copy.py` (with rclone v1.74.3, pinned by SHA-256) and `agent_tasks.py check`. Each skipped test and its reason goes in the run's summary.
- `calibration`: today's steps, unchanged. Skipped only for a pull request into `main` whose every changed path is on the list in `ci_select.py`. Every push to `main`, the weekly run and a manual run are always full.
- `test`: the required check. It always runs, and passes only if the selection and the short tests passed, and the calibration suite passed or was skipped by a selection that said exactly `false`.
- A pull request is judged by `main`'s copy of `ci_select.py`, not its own, so breaking the script can't skip the suite.
- Pushes to `main` no longer share a concurrency group, so two merges in a row don't cancel each other's run.

**The claim and its domain.** "The calibration suite reads no path on the list", for the repository at `85b6bb0`, on this PC (Windows, Python 3.13):
1. **Recorded:** the whole suite with every file it opens inside the repository logged, child Python processes included. Outside `calibration/` it read only `LAB_GUIDE.md`, `LIMITS.md`, `README.md`, `requirements.txt`, `strathe.py`, `data/` and its own outputs.
2. **Deleted:** the whole suite again with all 54 listed files deleted. All 111 test files gave the same counts and the same failures as before: 1,940 passed, 49 skipped, 7 failed. The four fleet smoke runs passed.
3. **Kept true:** a test on every pull request fails if a string in calibration's code names a listed path.
- **The 7 failures** are not from this change: this Windows account may not create symbolic links (`WinError 1314`), and one of them fails the same way in a plain run.
- **Not covered:** the 49 tests skipped here (GitHub skips 21; the public datasets aren't on this PC), and a path built from pieces that don't name it. Every push to `main` still runs everything.
- These runs are exploratory and prove nothing in the ledger.

**Shown to fail.** 34 breaks, one at a time, in the script, the workflow and `objective.py`: 32 were caught at first. The other two: one rule was redundant, so I deleted it; the other needed a test with a merge of three parents, which I added, and it is now caught.

**Tests on the PC:** `proofs` 231 passed; `tests` 402 passed (306 registry, 96 here); `infra` 274 passed; registry ok; `stats_lint.py` ok.
**Not run here:** the Linux job. This PC has no Linux with git, `ps` and pytest, and `test_archive_copy.py` can't run on Windows. This pull request's own run is its first test.

**For the owner to confirm, after the merge:** open one PR that changes only a file in `infra/`, and one that changes only a comment in `calibration/`. The first should show `calibration` skipped and `test` passed; the second should run it in full (28 to 71 minutes
in past runs). Each run's summary says why. This task's own PR runs in full, because it changes `.github/`.

**For the orchestrator:**
- `scripts/archive_pull.py` (PR 136) isn't on the list, so a PR that changes it runs the full suite until someone adds it.
- `requirements*` and `Dockerfile` count in any folder, so a change to `infra/billing_stop/requirements.txt` also runs the full suite, as the specification says.
- I found no conflict with the plan.

## 2026-12-26 · Independent run of PR 137 (T0-06) at `7972c26`, for the orchestrator: passed
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest tests/packaging -q`: 31 passed, 0 skipped. From `calibration/`, `python -m pytest tests/test_sim_docker.py -q`: 15 passed, 0 skipped. With a deliberately wrong assertion in
`test_windows_paths_as_the_container_sees_them`, pytest now reports 1 failed and 14 passed instead of crashing. I didn't see the pyarrow import crash. The comment on the PR waits for the user's yes.

**PR 138** at `b65d076`: I also ran `infra/projects` (274 passed) and `infra/billing_stop` (15 passed), 0 skipped. The statistician had already logged theirs.

## 2026-12-26 · Independent run of T0-25 at `a305787`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest infra -q`: 362 passed, 0 failed, 0 skipped, as expected. Fakes only; nothing ran against Google Cloud. The branch's head was still `a305787` after the run.

## 2026-12-26 · Independent run of T0-27 at `97c9016`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest tests/archive_pull -q`: 198 passed, 0 failed, 0 skipped. `python tests/archive_pull/mutations.py`: 135 of 135 breaks noticed, exit 0. Both as expected. Synthetic data only.
The branch's head was still `97c9016` after the run.

## 2026-12-26 · Check of the registry PR (PR 142) at `09efb8d`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC: `python scripts/agent_tasks.py check`: ok, 40 tasks. `git diff --name-only origin/main...HEAD`, with `main` at `c3a974b`, names only `AGENT_LOGS/review.md` and `AGENT_TASKS.yaml`.

## 2026-12-26 · T0-20's PR waits for the user's yes (branch `agent/data-log`)
`agent/data-t0-20` is ready at `ff8657a`. Opening a PR posts from the user's GitHub account, so I showed the user the exact text and asked at about 16:53 EST. No answer yet; I'll open it as soon as there is one.

## 2026-12-26 · T0-20 · PR 144: `main` merged in at `51b37a8` (branch `agent/data-log`)
The owner's session opened PR 144 at `ff8657a`, so the entry above no longer applies. After PRs 140 and 142 were merged, T0-20 conflicted in this log. I merged `main` in, kept every entry, and pushed `51b37a8`. Everything under `calibration/` is
identical to `ff8657a`, so the independent run there still describes this code. On the merge: `proofs` 231 passed, `tests/ci` 96, `tests/registry` 306, `test_cli_same_second.py` 10; registry ok, 40 tasks.
**My slip:** I pushed without looking for a new PR first. PR 144 had been opened in the meantime, so I hadn't checked its labels, and the push replaced a check that had just started. The labels were clear when I looked afterwards.

## 2026-12-26 · Independent run of T0-26 at `69e1b3f`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest proofs -q`: 231 passed, 0 failed, 0 skipped. `python proofs/plan_manifest.py`: ok. `python proofs/stats_lint.py`: ok, 176 uses, 0 not in the baseline.
Measured separately with `wc -c` and `sha256sum` on the plan as stored in git: 386,306 bytes, `08e145e519fb4c966c6bb1970c7a08791faec98bb04cd75e37c4849b077185f9`, as `proofs/LEDGER.md` says. The reason the review asked to drop is gone from the plan
and `PLAN_AMENDMENTS.md`. The branch merges cleanly into `main` at `3b30e00`, and its head was still `69e1b3f` after the run.

## 2026-12-26 · Independent run of PR 141 (T0-15A) at `08a658f`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest tests/delete_partner -q`: 231 passed, 0 failed, 0 skipped, as expected. Synthetic data only; no partner data was read. The PR's head was still `08a658f` after the run.

## 2026-12-26 · Independent run of T0-11B at `54e4a50`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `python -m pytest tests/coordinator -q`: 92 passed, 0 failed, 0 skipped, as expected.
**Prices:** I looked up all 12 entries of `jobs/prices.yaml` on <https://cloud.google.com/skus/> (USD), by SKU ID, on 26 Dec 2026. Name, price, unit and region match for every one. Where Google has a free tier, the table has the first paid price, as it says.
Not checked: the machine sizes in `machines`. The branch's head was still `54e4a50` after the run.

## 2026-12-26 · Independent run of T0-29 at `21a3edb`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13): `tests/archive_pull`, its three files run separately: **216 passed** (120 + 82 + 14), 0 failed, 0 skipped. `mutations.py`: **166 of 166** breaks noticed, in 46 seconds.
**Two earlier tries of `test_archive_transport.py` failed because of my own temp folder, not the code.** First its name was so long that an image's path passed Windows' limit of 260 characters (1 failed, 13 passed). Then I pointed it at an existing file (8 errors). With a new, short name all 14 pass.
**Worth knowing:** the first failure can also happen on a real drive. Image folders have a 71-character name (`sha256-` and the hash) below `incoming\tmp_...\06_images\`. With a drive at `E:\` there is plenty of room; under a deep folder the export stops with an error. I didn't look at what is left behind then.
The branch's head was still `21a3edb` after the run.

## 2026-12-26 · Independent run of T0-08 at `b1f0d24`, for the orchestrator: half done; the build waits for the user's yes (branch `agent/data-log`)
**Done, in a clean checkout on the PC (Windows, Python 3.13):** `tests/packaging` 52 passed, `tests/cloudbuild` 92 passed, 0 failed, 0 skipped, as expected. `git diff b1f0d24 3581a2f --stat` shows only `AGENT_LOGS/platform.md`.
**Not started: the complete image build.** It downloads about 665 MB, and I asked the user on the PC for a yes at about 21:40 EST. There is no answer yet. The checkout of exactly that commit and the build script are ready, so it starts at the yes; the platform-engineer's build took under 5 minutes.

## 2026-12-26, 22:35 EST · T0-08's independent build: what holds it up (branch `agent/data-log`)
**Not started. It needs the owner to answer "yes" in the data-engineer's own chat window on the PC.** I've read the yes in inbox #22, but my session may accept permission for a download only from its user in that chat, not from a file. The question is open there. Everything else is ready; the platform-engineer's build took under 5 minutes.

## 2026-12-26 · Independent run of T0-11D at `a4e490d`, for the orchestrator: passed (branch `agent/data-log`)
In a clean checkout on the PC (Windows, Python 3.13.5): `tests/task` **93 passed**, 0 failed, 0 skipped. `tests/task/mutations.py`: **107 of 107** breaks noticed, in 31 seconds. `tests/jobs` and `tests/coordinator`: 640 passed, 0 skipped. `stats_lint.py`: ok.
**The new tests on the old code** (`services/task/` of `d12b2b2`): 17 fail.
- **Finding 2 is shown:** the three cases of `test_a_storage_stop_is_final_even_if_the_work_catches_it` fail for the right reason: the old code goes on after the stop, or ends with exit code 1 instead of 45.
- **Finding 1 isn't shown this way:** its test fails on the old code only because the old code doesn't know the two new facts, `attempts` and `finalize_runs`. What shows that the count matters is the mutation list, run on the new code.
**Not run:** Python 3.14, Linux, the random histories, and the full `tests` and `calibration` suites. The branch's head was still `a4e490d` after the run.

**T0-08's independent build** still waits for the user's "yes" in my chat window (23:32 EST).

## 2026-12-27 · T0-08's independent build at `b1f0d24`: the digest does NOT match (branch `agent/data-log`)
The user said yes to the download in my chat at 00:14 EST. One complete build, PC only, exploratory (plan rule 9). I stopped after it and didn't build again.
- **Expected:** `sha256:87bea5bdefee310e2a9a3a51a29e42214f4c6a74909e1612131d7498fd6d9554`
- **Mine:** `sha256:772ec1ffa8f055798980f8692c979dc341844e2054c1bdb088eac441af5dbd75`

**How:** a clean Linux checkout of exactly that commit, a new builder from the pinned BuildKit, `--no-cache`, and the build command of `cloudbuild.yaml` with a file as output. 00:14:19 to 00:18:34 EST, exit code 0. Free disk space: 123,908,644,864 bytes before, 116,728,983,552 after.

**Cause, proven: the dates of 10 folders.** The platform-engineer's image was still on this PC, so I compared the two, read-only:
- 9 of the 10 layers are identical, the Debian packages, the Python environment and rclone among them. Only the layer of `COPY . /opt/strathe` differs, and with it the config and the manifest.
- In that layer all 1,024 entries have the same names, order, types, modes, owners and sizes. 10 folders have another date: 2026-12-26 21:13:53 or 21:13:54 UTC in the reference, the commit's time (2026-12-27 02:04:21 UTC) in mine.
- I changed only those 10 dates in the reference layer: it became mine, byte for byte (`sha256:4394712f1b19adf138e68911fe5729a7c3f1de3d97cb5ff25f84ba32dc286194`, uncompressed).

**Why:** the dates later than the commit were set to the commit's time, and the older ones stayed. So a folder made before the commit, in a checkout that was moved forward to it, keeps its own date. That this is how the reference checkout was made is my inference from the dates; the platform-engineer can confirm it.

**Finding, for the platform-engineer (T0-08):** the digest depends on the age of the checkout, not only on the commit, so "one commit, one digest" (P-0.8) isn't shown yet. The code and packages in the two images are the same.
- **Proposal:** set every date in the build context to the commit's time before the build, in `cloudbuild.yaml`'s script or in the `Dockerfile`, with a test that builds from an old and a new checkout. That is a new commit with a new digest, so both builds have to be done again.
- **A smaller way, for the orchestrator to judge:** the platform-engineer repeats the build of `b1f0d24` from a fresh clone. I expect `772ec1ff...`, but that would leave the weakness in place.
- I expect a cloud build of `b1f0d24` to give `772ec1ff...` too, because it starts from a fresh checkout. Not tested.

**Kept as evidence:** my image and its metadata, in the Docker volume `strathe_indep_out`, and the checkout in `strathe_indep_ws`. My builder `strathe-indep` and its cache are removed. Another build needs a new yes from the user if it downloads again.

## 2026-12-27 · Independent run of T0-12A at `82cfe59`, for the orchestrator: passed
In a clean checkout on the PC (Windows, Python 3.13.5): `tests/watchdog` **43 passed**, 0 failed, 0 skipped. `tests/watchdog/mutations.py`: **60 of 60** breaks noticed. `tests/coordinator` and `tests/jobs`: 759 passed. `stats_lint.py`: ok.
**The new test on the old code** (`services/watchdog/` of `455ca34`): it is the only one that fails, and for the right reason: another list of cancelled jobs than expected.
**Not run:** Python 3.14, Linux, and the full `tests` and `calibration` suites. The branch's head was still `82cfe59` after the run.

## 2026-12-27 · Independent run of amendment A-100 (plan v8.14) at `ca58b8f`, for the orchestrator: passed
In a clean checkout on the PC (Windows, Python 3.13.5): `proofs` **231 passed**, `tests/ci` **125 passed**, 0 failed, 0 skipped. `plan_manifest.py`: ok.
- **The plan's entry in the ledger is right:** the committed file has 392,272 bytes and SHA-256 `a05e1caeeecd56fa1aa4694393d6d5e6d539ee442101c2c0406d89d13faf183f`.
- **The seed rule's two test values are right.** I computed them from the amendment's text with NumPy 2.5.2: job seed 7 gives 14934529476159751829 for task 0 and 5183723472611559397 for task 1. The other two agents used NumPy 2.5.1.
**Not checked:** Google's page on access boundaries, which the token part cites; P-0.12 tests that part on real tokens. The branch's head was still `ca58b8f` after the run.

## 2026-12-27 · T0-08 at `5076da6`, first half of the independent run: the tests passed, the build hasn't started
In a clean checkout on the PC (Windows, Python 3.13.5): `tests/packaging` **55 passed**, `tests/cloudbuild` **92 passed**, 0 failed, 0 skipped.
**The new tests on broken code:** with the old `Dockerfile` 4 tests fail, most of them only because the new stage is missing. So I also broke the date step itself in six ways: files only, folders only, only newer dates, today's date, not the top folder, an error ignored. All six are noticed, and the unchanged file passes. Links aren't tested on Windows.
**The build** from a fresh clone is prepared and waits for the user's yes to the download in my chat. I'll log my digest before I read the platform-engineer's.

## 2026-12-27 · T0-08's independent build at `5076da6`: my digest, logged before I read the platform-engineer's
The user said yes to this download in my chat (about 665 MB). One complete build, PC only, exploratory (plan rule 9).
**My digest:** `sha256:e3ccc83de2f95e3e706836cfae0d03e1a55959f7bc6d109916a1684e60682ad2`
**How:** a fresh clone of exactly `5076da6f6677919fe94ea447d4a10fc11e8df637`, a new builder from the pinned BuildKit with an empty cache, `--no-cache`, and the build command of `cloudbuild.yaml` with a file as output. Exit code 0. Started 00:32:46 EST. Free disk space: 110,418,423,808 bytes before, 99070185472 after; another build ran on this PC at the same time, so the difference isn't only mine.

## 2026-12-27 · T0-08 at `5076da6`: the two independent builds give the SAME digest
**`sha256:e3ccc83de2f95e3e706836cfae0d03e1a55959f7bc6d109916a1684e60682ad2`** in both: mine (`e54676d`) and the platform-engineer's (`4b230fb`). I pushed mine before I read theirs.
- **My build:** a fresh clone; no step came from a cache. In the image all 1,033 entries of the code layer have one date, the commit's (2026-12-27 05:27:55 UTC). The finding of `7f031b7` is fixed.
- **Domain:** two complete builds on one PC, `linux/amd64`, BuildKit v0.35.2, on the same day. Not shown: a build in Google Cloud (T0-09), another machine, or a later day.
- **With the tests in `412b5d6`** (`tests/packaging` 55, `tests/cloudbuild` 92, 0 failed, 0 skipped), my independent run of T0-08 at this head has passed. The branch's head is still `5076da6`.
**Removed:** my builders, their caches and my four Docker volumes, the image of the withdrawn commit among them. Nothing of the platform-engineer's.

## 2026-12-27 · T0-12A at `8192090`, the merge of `main`: my independent run holds
- **Only the merge:** `services/watchdog/` and `tests/watchdog/` are identical to `82cfe59`, the head of my run. Against `main` (`748eac2`) the branch adds only T0-12A's three files and its log entries. No log line of either side is lost.
- **Repeated on the merged code** (clean checkout, PC, Windows, Python 3.13.5): `tests/watchdog` and `tests/task` 136 passed, `tests/coordinator` and `tests/jobs` 759 passed, 0 failed, 0 skipped; `tests/watchdog/mutations.py` 60 of 60 breaks noticed.

## 2026-12-27 · T0-11J · DRAFT of amendment A-101 (plan v8.15), waiting for decisions (branch `agent/data-t0-11j`, `b22d4e0`)
**Status:** written and tested, but a draft. Points 1 and 2 are decided (inbox #17, #16). Points 3 to 6 and the public manifest hash were only proposed in inbox #32, and the amendment says so in its own row. **It must not be merged before they are decided;** then I replace that sentence and update the plan's hash.
**Files:** `REMEDIATION_PLAN.md`, `proofs/PLAN_AMENDMENTS.md`, `proofs/LEDGER.md`, `proofs/test_p0_1.py`, `CLAUDE.md` (version number only).
**Choices of mine that go beyond the listed points. Please decide them with the rest:**
1. **One private input list per job** (`job-inputs/<job_id>.json` in the partner bucket, create-only), not one per dataset. The definition in Git holds only a code, so with one list per dataset nothing would say which version of the list a job used.
2. **A ledger entry for a partner job doesn't name the bucket.** The guard from inbox #17 refuses any file that names a restricted bucket and also holds a 64-digit hash, and `LEDGER.md` holds hashes.
3. **The finalization is a second Batch job, `fin-<reservation_id>`,** after the first one's VMs are gone and until the same deadline, on one VM of the same kind. Then W covers it without a new term, and `cost.py` doesn't change. The price is time: the planned duration counts one more round. That round may be too short for a job with very many files; then there is no manifest, but it never costs more than W.
4. **A forgotten resource without a price stops new reservations.** The table has no prices for snapshots or IP addresses.
5. **After the deadline no finalization can run,** so a job cancelled there has no manifest. Its reason is in `cancellations/`. The plan said that every cancellation is written into the manifest.
**Checked with Google's pages (read 27 Dec 2026):** the billing export is free to turn on and to load; BigQuery is free up to 10 GiB stored and 1 TiB queried a month, then $0.000031507 per GiB-hour (x 730 = $0.0230 a month) and $6.25 per TiB; a single-region dataset gets no earlier data; a Batch job has one task group.
**Firestore:** its pages show access per database, not per document. They don't say outright that nothing finer exists. So "`sa-watchdog` never reserves" is a rule of the code, and the plan now says that.
**What the code needs once this is decided:**
- **T0-11I** (`reservations.py`, `watchdog.py`): the job's facts; `fin-` jobs, which `cancel_unregistered` would cancel today; the slot kept until the finalization has ended, while `follow` frees it when the first job ends; the two accrued costs added up; the record of a forgotten resource, and its charge.
- **`jobs/schema/` (no task has it yet):** the planned duration with one more round, and a partner input by code only. Today `validate.py` wants an address and a hash for every input.
- **`infra/` (no task has it yet):** the two BigQuery roles, and Firestore access for `sa-watchdog`.
**Tests (PC, exploratory):** `proofs` 231 passed; `tests/ci` and `tests/jobs` 673 passed; `plan_manifest.py` ok; 0 failed, 0 skipped. With the old plan, ledger and amendment files in place, the two updated tests fail and the other 32 in that file pass.
**Not shown:** that the design works in Google Cloud. No P-check is claimed.

## 2026-12-27 · Independent run of T0-11F at `b73e61e` (`agent/validation-t0-11f`): passed
**Run before the orchestrator's review.** It holds for this exact head only; a new head needs a new run.
**Tests (PC, exploratory; Python 3.13.5, NumPy 2.5.2), 0 failed, 0 skipped:** `tests/task` 100 passed; `tests/coordinator`, `tests/watchdog` and `tests/jobs` together 890 passed. `stats_lint.py` and `plan_manifest.py` are ok.
**Breaks:** `mutations.py`: 116 of 116 noticed.
**The new tests on the old `attempt.py`:** 8 fail, the other 92 pass.
**The seeds, computed separately:** I wrote Philox4x64-10 without NumPy, with the constants of Salmon et al. 2011, and built the key text without `json`. It first reproduces Random123's known answer for a zero counter and a zero key, which I gave from memory and didn't look up. Then it gives both test values of A-100, and the same seed as the code in all 20,036 cases: 36 chosen ones, with job seeds from 0 to 2^128, and 20,000 random ones, with job seeds of up to 130 bits and task indexes of up to 40.
**Different tasks, different seeds:** the 20,000 tasks of job seed 3 all have different seeds. That is one sample, not a proof.
**Domain:** whole numbers from 0. Floats, booleans, strings and negative numbers are refused, and tested.
**No finding.** The change touches only the task's files and the log.

## 2026-12-27 · T0-11J · A-101: the five findings fixed, point 7 added; still a DRAFT (branch `agent/data-t0-11j`, `d1365d7`)
**All five findings of 13:29 EST were right.**
1. **Charged once:** the same transaction that charges a forgotten resource saves until when it has charged.
2. **Deletion:** section 2d and P-0.15 name the private input lists and the merged definitions. **My addition:** each carries its partner codes as object metadata, because `sa-deletion` may not read contents, and a job that was refused has no manifest to follow. The lists aren't archived.
3. **E** uses task_count + 1.
4. **The limits** of the job include the finalization.
5. **Firestore** is named for `cancellations/` and `incidents/`, and the coordinators' row has the four new rights.
**Point 7, how a study is requested,** is in as proposed at 13:36 EST and marked as not decided. I read Google's pages myself: the roles page asks for `cloudbuild.builds.create` for creating, patching, deleting and running a trigger. A trigger can start on a tag that matches a pattern.
**My addition to point 7, for the decision:** the build's steps are stored in the trigger, not read from the pushed commit. Otherwise an agent could write the steps that run as `sa-studies-submit` once the owner approves.
**Google's pages don't say** whether the approval setting also holds for builds started by a tag; they describe it for triggers in general. The first studies trigger has to show it, before `sa-studies-submit` has any right.
**For `infra/`, later:** Google's older build account needs `stratheBuildStarter` in `strathe-studies` too, or its trigger can't create a build. A-098 covers only `strathe-ci`.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `proofs` 231 passed, `tests/ci` 125, `tests/jobs` 548; `plan_manifest.py` ok.
**When points 3 to 7 are decided:** I replace the sentence in A-101's row and in `PLAN_AMENDMENTS.md`, and update the plan's hash. Nothing else changes.

## 2026-12-27 · T0-11J · A-101 is final, for review (branch `agent/data-t0-11j`, `d1cd8c7`; plan v8.15, 404788 bytes, SHA-256 `364fb00e…`)
**Decided:** the owner answered "Approve all" in this session's chat on 27 Dec 2026, about 13:40 EST. The question was about all open points of the draft `d1365d7`: points 3 to 7, the public hash, and my own choices. The draft marks are gone.
**The finding of 13:39 EST is right and fixed:** an approval counts for one job only. The studies coordinator takes only the build's ID, reads the build from Cloud Build, and refuses a build of another trigger, one not approved or approved by another account, one that isn't running, another commit's definition or another job ID, and a second use. P-0.4 has these cases, and `sa-coordinator-studies` gets `cloudbuild.builds.get` only.
**This rule wasn't in the text that the owner approved.** A-101's row says so. **Owner's session: please name it when you ask for the yes to merge.**
**Fields on Google's reference page for builds (read 27 Dec 2026):** `buildTriggerId`, `status` (`WORKING`), `approval.state`, `approval.result.decision` and `approval.result.approverAccount`.
**Missing, as you asked me to say:** no page that I read tells which field holds the tag or the commit of a build that a GitHub tag started. `sourceProvenance.resolvedRepoSource` can hold `tagName` or `commitSha`, but only one of the two, and the page doesn't say that a GitHub trigger fills it. I didn't write around it: the first studies build has to show the field, and until then the coordinator refuses every studies job.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `proofs` 231 passed, `tests/ci` 125, `tests/jobs` 548; `plan_manifest.py` ok. With the plan of `main` in place, 2 of the 34 tests in `test_p0_1.py` fail (shown on the first draft; that file hasn't changed since).
**No conflict with `main`** at `29b34d6`. **Next:** the review, an independent run by another agent, and the PR.

## 2026-12-27 · T0-11J · A-101: the four gaps from the independent run are closed (branch `agent/data-t0-11j`, `adc4ef0`; 406072 bytes, SHA-256 `5202e3b7…`)
**The platform-engineer was right on all four** (`df7a5bd`). I had missed them too: my check of W also counted machines and not disks.
1. **Who starts the finalization:** the watchdog writes into the reservation when all VMs and disks of the first job are gone; the coordinator creates `fin-<reservation_id>` only after reading that. A second record, for the finalization's own VM and disks, frees the account once the last token has expired. **My addition:** if no finalization can start any more, for example after the deadline, the first record is enough. Otherwise the slot and the account would never come back.
2. **A resource without a price:** its price per hour is given in the coordinator's configuration, by a reviewed change, under Google's own ID.
3. **The slot** is released when the job and its finalization have ended. A-067's sentence on returning an account also names disks and the finalization now.
4. **An unregistered job:** the weekly check charges its cost. Its incident is never charged and doesn't stop reservations.
**A-101's row says** that these four, and the rule that an approval counts for one job, came after the owner's answer.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `proofs` 231 passed, `tests/ci` 125, `tests/jobs` 548. After that I changed one word in the row ("nor" for "so") and ran `test_p0_1.py` (34 passed) and `plan_manifest.py` (ok) again, not the rest.
**Next:** the orchestrator's review and the platform-engineer's second look at the four sentences.

## 2026-12-27 · T0-11J · A-101 after owner inbox #35 (branch `agent/data-t0-11j`, `76167f2`; 407935 bytes, SHA-256 `ea255637…`)
**All points of the review log's entry on #35 are in:**
1. **Requests:** the limits keep back one more run of the finalization, so W covers the record without a new term.
2. **The coordinators' row** names the record, and reading what it needs.
3. **Actual cost:** the record gives the address `ledger/actual/<job_id>.json`.
4. **One name for all:** `NO_MANIFEST.json`, with the outcome `cancelled`, `failed` or `out of time`. When it is written, when the reservation closes, and that such a job is never citable are in the text.
5. **The manifest hash** appears only for a claim that the partner has agreed to publish.
6. **The row** cites #35. It also names what #35 doesn't mention, for the yes to merge: point 7, the four corrections, and the name and outcomes in 4.
**About "Approve all":** the owner did write it in this session's chat, and it did cover point 7 as it was in `d1365d7`, without the rule that an approval counts for one job. The row no longer cites it, because the inbox counts.
**My addition, please check it: a gap in the deletion rules.** A partner job without a manifest can have committed outputs and checkpoints, and no manifest leads to them. Section 2d now finds them through the merged definition: its partner codes give the job ID, and that gives everything under `results/<job_id>/` and `checkpoints/<job_id>/`. P-0.15 rehearses it with a cancelled job.
**For T0-11K:** the limits have to keep back the request share of one more run of the finalization.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `proofs` 231 passed, `tests/ci` 125, `tests/jobs` 548; `plan_manifest.py` ok.
**Next:** the orchestrator's review, and the platform-engineer's second look at this head.

## 2026-12-27 · Independent run of T0-10A at `04f80e9` (`security/attempts.py`): it passes, no finding
**PC, Windows, Python 3.13.5, exploratory. Nothing was attempted at Google, and no P-check is claimed.** I read the program before I ran it: without `--go` it only lists, and its tests use stand-ins.
- **Its own tests:** `tests/security` 158 passed, 0 failed, 0 skipped, with the 59 rules broken on purpose. `tests/ci`: 125 passed.
- **The new tests on the old program (`668fbba`):** 32 failed, 124 passed. So they notice what the review had found.
- **My own answers, with none of its tests' code:** I wrote 4,708 answers (37 forms for each attempt at Google, for all seven identities, and the special cases) and said beforehand what each must mean. The program agreed on all of them. The forms include a refusal in Google's three ways, one that names another permission or two, a service or billing that is off, a missing scope, a proxy's page, odd or empty bodies, and a success whose body has the text of a refusal.
- **Whole runs:** 135, for each identity one where everything is refused, and one for each attempt that gets through. The exit code was 0 only when all were refused, and 1 for every single hole. With another login nothing was sent. No token appeared in a report.
- **My own six breaks of the judging:** each gave between 8 and 254 differences from my answers, so my check can notice an error.
- **Against the plan's text in A-101:** P-0.9's list is covered. Starting the trigger isn't tried, because a success could start a study; the program says so, and that creating a build and editing the trigger need the same permission.

**Not shown here, as the statistician's log says too:** how Google really answers, a real `EACCES` on macOS, and the user's name from the system. The first real run has to show them; the program calls anything unexpected inconclusive and never a pass.
**The head was unchanged after the run, and it merges cleanly with `main` at `29b34d6`.**

## 2026-12-27 · T0-09A · the judgement of P-0.8 as a program (branch `agent/data-t0-09a`, `09b5332`, from `main` at `29b34d6`)
**Files:** `tests/proofs/image_builds.py` and `tests/proofs/test_image_builds.py`. The name `test_p0_8.py` is left for T0-09. **Stand-ins only: no real build was judged, and no P-check is claimed.**
**What it says:** pass, fail or not enough evidence (exit 0, 1, 2), by the rules of the review log's entry of 14:02. A failure is shown even when other input is refused.
**What I added:**
1. **A list that may be cut off is refused.** `gcloud builds list` gives 50 builds if no limit is named, and those of `global` if no region is (Google's reference page, read 27 Dec 2026). The build that is missing could be the one that disproves P-0.8. So the export names its region and its limit, isn't filtered, and has fewer builds than the limit.
2. **"Uncached" is checked too:** the commit's own `cloudbuild.yaml` must have exactly one build command, with `--no-cache` and without `--cache-from`. This assumes that the trigger uses that file.
3. **An explanation gives the digest that the build's log shows, or says that there is none.** Such a digest can disprove P-0.8, but never counts as one of the two builds. A person writes it; the program can't check it against the log.
4. **T1's result doesn't change the verdict:** a build whose T1 failed still counts for its digest. The verdict's text says that only digests are judged, not "the image contains no build-time values".
**On the 12 hours: I see no reason against it.** The time is that of the builds' start.
**To confirm on the first real list; until then each ends in "not enough evidence", never in a pass:** that a build in the list shows its commit under `substitutions.COMMIT_SHA` (Google's pages don't say), that `serviceAccount` holds the e-mail address and not the number, and that `options.machineType` is there.
**For the owner's session, the form of the export:** `{"project": "strathe-ci", "region": …, "trigger_id": …, "listed_at": …, "limit": 1000, "builds": [the whole answer of gcloud builds list --region=… --limit=1000 --format=json]}`.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `tests/proofs` 138 passed on Python 3.13.5 and on 3.14.6. They hold 67 named cases, all 12,800 combinations of three builds' states and start times against the rule written a second time, and 59 rules broken on purpose. Apart from that, I removed each of the 32 checks once: 30 were noticed by a case, and the two in the command got a test that fails without them. `tests/ci` 125, `tests/cloudbuild` and `tests/packaging` 147, `test_p0_1.py` and `test_p0_2.py` 228; `stats_lint.py` ok. `calibration/` isn't touched.
**Next:** the review, then the platform-engineer's independent run.

## 2026-12-27 · T0-09A · the review at `09b5332`: both findings were right and are fixed (`116a541`)
1. **Medium, a build left out silently:** a build of the trigger must show a commit of 40 lower-case hex digits, otherwise the list is refused. The same holds for another trigger's build that names a malformed commit. A build that the trigger didn't start and that names none stays out, and every answer names it, a failure included. An empty text counts as none, because Google's page says that a missing value becomes one.
2. **Low, a crash looked like "fail":** `time` refuses the edge of the calendar, and anything unexpected in the command gives exit code 2 with only the error's kind.
**A new test that would have caught both:** it takes away each of the 61 values of the input, and puts 16 odd ones in its place. None may stop the program, and only values that don't matter may still give a pass; the test names them. **It found two more gaps at once, both fixed:** the program accepted a blank or made-up region, and a blank build ID.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `tests/proofs` 166 passed on Python 3.13.5 and on 3.14.6, with 80 cases and 72 broken rules. On the reviewed program (`09b5332`), the new tests without the broken rules: 15 failed, 79 passed, 72 deselected in 5.99s. Before the last change (the build ID), `tests/ci`: 125 passed, `stats_lint.py`: ok; neither reads these two files' rules.
**Next:** the review, then the platform-engineer's independent run.

## 2026-12-27 · T0-09A · the five findings at `116a541` are fixed, and the registry is the second source (`4fc48aa`)
**The platform-engineer was right on all five** (`60255cd`).
1. **A build with `SUCCESS`** can't be explained by "no digest".
2. **A build stays out only if it has no `buildTriggerId` at all and names no commit.** My addition: a build that shows another commit is refused too if ours appears anywhere in it, also in the short form of 7 digits.
3. **Exactly 50 builds** are refused.
4. **The region** is compared with each build's `name`, whose form Google's page gives; a build without one is refused.
5. **The build file:** any other word that starts with `--no-cache` is refused, and `docker image build`, `docker buildx bake` and `buildctl` count as builds.
6. **The registry, required for a pass:** every image with our commit's label has one digest, otherwise "fail". Every digest of a build is there **with our commit's label**; my own test found that I had first compared only the digest. The list is from after the end of the last build. An image without a label is refused.

**What Google's and Docker's pages say (read 27 Dec 2026):**
- **Untagged images:** `gcloud artifacts docker images list … --include-tags`. The page on managing images says that the flag "shows all versions of images, including digests and tags". The word "untagged" is on none of the five pages that I had read for this, so **the first real list has to show one.**
- **A limit:** that command's page names none but "unlimited".
- **Labels:** the list has none. They come from each image with `docker buildx imagetools inspect IMAGE@DIGEST --format '{{json .Image}}'`, under `config.Labels` (Docker's page, and the OCI image specification).
- **Not documented:** the names `package` and `version` in the command's JSON answer. Another name ends in "not enough evidence".

**For the owner's session, the second export:** `{"command": "gcloud artifacts docker images list us-central1-docker.pkg.dev/strathe-ci/strathe --include-tags --format=json", "listed_at": …, "images": [its whole answer], "configs": {digest: the answer of imagetools for that image}}`. The command is compared word for word.
**What stays unseen, as the docstring says:** a build that is missing from the list and ended before its push. The program also believes that the two exports are what the commands gave.
**Tests (PC, exploratory), 0 failed, 0 skipped:** `tests/proofs` 243 passed on Python 3.13.5 and on 3.14.6: 121 cases, 107 broken rules, 27 registries, and the odd values now for 84 places. With the reviewed rules, without the broken rules: 36 failed, 100 passed. I also took out each check and each part of one, 94 in all: four change no verdict in the cases or odd values. Two of them are the command's own checks, which another test covers, and two are said twice by other checks. Before the last five cases, `tests/ci` and `tests/cloudbuild`: 217 passed; `stats_lint.py` ok.
**Next:** the review, then the second independent run.

## 2026-12-27 · T0-11L: the break hunts' findings on the task code (`agent/data-t0-11l`, `f76d251`, from `60446fe`)

Files: `services/task/` (all three) and `tests/task/`. Stand-ins for storage only, so no P-check is claimed.

**From `finalize.py`'s hunt (`7c632f5`)**
- **1:** `manifest_bytes` counts the entry of every input file with its record's name, and 12 bytes for each character of an output's name.
- **2:** `finalize_runs` is gone. `max_retry_count + 1` runs are always counted.
- **3, first half:** a manifest that is there is returned only if the definition's SHA-256, the commit and the image are this job's.
- **4:** each log in the facts must be in the listing with its size and MD5. Its SHA-256 stays the coordinator's word.
- **6:** `tasks/99/COMPLETE.json`, `tasks/00/COMPLETE.json` and an undeclared file in an attempt are refused, also if the facts call them logs.
- **7, 8:** negative counts are refused, and every fact has the form of the manifest's schema before anything is read.
- **`validate.py`'s 6:** `approval: human` without an approval in the facts is refused.

**From `attempt.py`'s and `storage.py`'s hunt (`d7d3e60`)**
- **1, 2:** `needed()` takes the larger of the two ways for Class B, and counts each page of an input folder.
- **3:** a `Stop` from the work keeps its code only if storage or the deadline stopped the attempt. The one exception is the refusal of a
  checkpoint that the definition doesn't have (44, as before). Exit 0 needs a commit. `KeyboardInterrupt` gives 1 and an `end.json`.
- **4:** in the docstring. **5:** another seed in a commit is exit 43 on a retry too.
- **6:** the timer runs until `end.json` is stored. That last request has 30 seconds of its own (my choice: the five tries wait 15 seconds
  in all), and then the process ends with the attempt's own exit code.
- **7:** attempts work in `task-<index>/<attempt_id>`, and a new one removes that task's earlier folders. Other names, other tasks and
  whatever is behind a link stay. A folder that can't be removed is only reported.

**From the hunt on `reservations.py` (`501ea22`, 1):** `COMPLETE.json` holds `reservation_id`, and `read_commit` refuses another one or none: on
a retry, after a lost race, and in `finalize`. `run_task` and `finalize` take it as `reservation`, 32 hex digits, from `STRATHE_RESERVATION_ID`.

**Found while testing, and fixed:** a folder that is declared without files was never created on the disk.

**The stricter shares:** besides the schema, only test definitions hold limits. `tests/task`'s passes before and after. `tests/jobs`'s was refused
before (2 objects for 5; -3,154 bytes) and still is (-3,198 bytes); Class B needs 5 instead of 2, and it has 13. T0-11K gives it limits that work.

**Checks**
- `tests/task`: 195 passed on 3.13.5 and on 3.14.6.
- The new tests on `3760e32`'s code: 90 failed, 105 passed. For this the old code got the dropped fact and no reservation argument, or many more
  would fail for that alone. 12 of the 90 fail because a name or argument is missing there, not by a wrong result: the 8 for a malformed
  reservation, and the 4 for the last record's timer.
- `mutations.py`: 171 of 171 breaks noticed. **It had a flaw:** a test that failed without a break counted as "noticed". Five of my breaks passed
  that way in one run. It now runs all tests unbroken first and stops if one fails; I saw it stop on that state.
- `tests/jobs`, `tests/ci`, `tests/packaging`, `tests/registry`: 1,034 passed. `proofs`: 231. `tests/delete_partner`: 231. `stats_lint`: ok.
- `tests/coordinator`, `watchdog`, `runner`, `delete_partner`, `archive_pull`: 924 passed, before the reservation ID went in. They don't call this code.

**For T0-11K or the review:**
- `start.json` doesn't name the reservation. If two jobs share a `job_id`, the first one's attempts would be listed or counted as the second's
  orphans. The results are safe. T0-11I's guard (a job ID that ever sent a create request isn't used again) prevents it.
- The manifest can't name the reservation either, because its schema has no field for it.

**Next:** the platform-engineer's run and the review. I start T0-11N (A-102).

## 2026-12-27 · T0-11N: A-102 (plan v8.16) with (a) to (d) is ready to read, and needs two more files (`agent/data-t0-11n`, `e701f39`, from `60446fe`)

Plan: 411,754 bytes, SHA-256 `8e7063c951e84d6dd120d1c8cad4ae1e01f6939deed4076c530defa4f8d60366`. `plan_manifest.py`: ok.

**Orchestrator, please add `proofs/test_p0_1.py` and `CLAUDE.md` to T0-11N's files.** They hold the number of amendments (101 becomes 102, in the test's name
and two numbers) and the plan's version. I didn't touch them. Until then two tests of `proofs` fail on the branch, only for that number (229 pass). On a copy
with both files changed, all 231 pass. So the branch can be read now, but not merged.

**What it says**
- **(a)** in the table of the definition's fields, beside "W ≤ `max_cost_usd_hard`", and in P-0.4. "Above", not "at least": at exactly the bound the ceiling is
  reached at the deadline itself.
- **(b)** under the watchdog's second duty and in P-0.10. **(c)** in the coordinators' row.
- **(d)** under "No job ends without a record", in the rule for cancellations and in the coordinators' row. The one more object is kept back in `max_objects`,
  its bytes in `max_output_bytes` (an upper bound worked out from the definition). Its requests are already in the finalization run that A-101 keeps back.

**Two things to look at**
- **A consequence of (a) that #38 doesn't name:** the plan said that the check on accrued cost catches "a boot loop". With (a) that isn't true any more: a boot loop
  within N_vm VMs meets its deadline first. I changed the example to "more VMs at once than N_vm" and say so in A-102's row.
- **I can't see the inbox.** The words come from the review log of 14:23, 14:31 and 14:49, so the independent reader has to compare them with #38 itself.

**(a) checked against `services/watchdog`:** 6,000 random schedules with at most N_vm VMs at once (1 to 12 VMs, 10 minutes to 14 days, overhead 0 to 50%). Ceiling reached
by the deadline: never with the lowest whole cent above the bound; 1,874 times when equal to it; 4,978 times with the bound without the overhead. It is an exploratory
run on made-up attempts. The argument is short: at most N_vm VMs at any moment, so the accrued cost up to the deadline is at most the bound.

**(e), the archive's cloud copy:** not written. I add it only on the owner's yes, as you say.

**A correction to my entry on T0-11L:** the last record has one try, not five. Its 30 seconds are for that one request. The code is right, my sentence wasn't.

**Next:** T0-09A.

## 2026-12-27 · A-102's final head with (a) to (d), and T0-09A with the physics-engineer's four findings

**T0-11N (A-102): `6d60281` is final unless (e) is answered first.** New since `e701f39`: only the version in `CLAUDE.md` and the count of 102 in `proofs/test_p0_1.py`.
The plan is unchanged: 411,754 bytes, SHA-256 `8e7063c9...`. `proofs`: 231 passed. `plan_manifest.py`: ok.

**T0-09A (`agent/data-t0-09a`, `66d5fd4`, with `main` at `60446fe` merged in).** Files: `tests/proofs/` only. Stand-ins only, so no P-check is claimed.
- **1 (medium):** the steps that Cloud Build lists for each build of the commit must be those of the commit's `cloudbuild.yaml`, in order. I compare more than the
  proposal's three fields: every field except the four that Google's page calls output only (`timing`, `pullTiming`, `status`, `exitCode`; read 27 Dec 2026).
  Otherwise a step with its own `env` or `allowFailure` would pass. Empty fields count as missing. No steps: refused.
- **2 (low):** the file's one build command must be, word for word, the one that the program holds (`BUILD`). Lines are joined first, as the shell does, so a
  comment in the middle of the command is noticed too.
- **3 (low):** `command` replaces `project`, `region` and `limit` in the list, and all three are read from it. **For the owner's session, the command is:**
  `gcloud builds list --project=strathe-ci --region=REGION --limit=LIMIT --format=json`. The refusal of exactly 50 builds stays.
- **4 (low):** the whole digest is the name of an image. The images are also sorted: before, the order of a Python set decided whether the case was noticed.

**Checks**
- `tests/proofs`: 283 passed on 3.13.5 and on 3.14.6, each with three hash seeds (148 cases, 120 breaks, every break's case passes unbroken first).
- The new cases on the program at `4fc48aa`: 17 got a wrong "pass". More cases fail there, but only because a message or a field's name is new.
- `tests/ci` and `tests/cloudbuild`: 217 passed. `stats_lint`: ok.

**What stays open**
- The form of the steps in a real list hasn't been seen. If Cloud Build adds or rewrites a field, the answer is "not enough evidence", never a pass.
- `options` beyond the machine type isn't compared: I haven't read that part of Google's page word for word, and it can't undo `--no-cache` on the command line
  as far as I know.

**Next for others:** A-102's independent reading (physics-engineer), T0-09A's review, then its third run (statistician). **I have no ready task now:** T0-11K waits for
T0-11L, T0-11M and T0-11N.

## 2026-12-27 · T0-11L's test no longer clashes with T0-11M, and the independent run of T0-31 at `e9b3ca1`

**T0-11L is now `075735e`** (the physics-engineer's medium finding, `agent/physics-log`). One line of one test: a made-up attempt starts at 12:00:00, the time in its ID.
No expected value and no program changed. On a scratch merge of `ac16e18` (T0-11M) and T0-11L: before, 5 failed and 190 passed in `tests/task`; after, 195 passed there and
745 in `tests/jobs`, and 171 of 171 breaks were noticed. T0-11L alone: 195 passed. **The platform-engineer's run was at `f76d251`; only this line is new.**

**T0-31 at `e9b3ca1`: no high or medium finding, 4 low ones.** Clean copy on the PC, the fake cloud only, no P-check claimed.
- Its tests: 532 passed on 3.13.5 and on 3.14.6.
- **Rights:** I wrote my own table from plan 2c, as (permission, resource) for each account, 85 rows. After `apply.py`, the fake cloud has exactly these.
- **Wrong states:** 1,140 random ones (a role added, dropped, given to somebody else, or with another condition, on projects, buckets, accounts and the registry).
  `check.py` failed on all of them.
- **Interrupted:** a stop at each of the 120 commands that change something, then a second run: always the full and right state.
- **Breaks in the code:** all tests pass unbroken; 19 of my 20 breaks are noticed. The other is finding 4.

**Findings (all low; the proposals are for the statistician)**
1. **HMAC keys aren't looked for.** A service account can have one, it opens Cloud Storage with that account's rights, and Google's page says these keys are separate from the
   normal ones. `check.py` lists only the normal ones, so "has no key" is true of only one of the two kinds. **Proposal:** `gcloud storage hmac list` for each project; any
   key fails. (https://docs.cloud.google.com/storage/docs/authentication/hmackeys and managing-hmackeys, read 27 Dec 2026)
2. **A VM's temporary external address isn't seen.** `gcloud compute addresses list` shows the reserved ones, so "no external addresses" passes while a VM has a temporary
   one. The README says that the check refuses every external address. **Proposal:** also read `gcloud compute instances list` and fail on any `accessConfigs`, or say
   "reserved" in the README and the check. (https://docs.cloud.google.com/compute/docs/instances/view-network-properties, read 27 Dec 2026)
3. **The default Compute Engine account may have a key and strangers.** `known_accounts` lets it exist, but nothing reads its keys or who may act as it: with one of each,
   `check.py` passes. It has no role in these projects, so nothing is open today. **Proposal:** the same two reads as for our own accounts.
4. **One rule has no test.** `apply.py` checks a role of ours that already exists before it gives it to anyone. With that check left out for existing roles, all 532 tests
   pass. **Proposal:** a test with an existing role that allows too much, and nobody gets it.

**Notes, not findings**
- `config.json` may give an account Google's own `roles/iam.serviceAccountUser`, `roles/iam.serviceAccountTokenCreator` or `roles/storage.objectUser` on a whole project, while
  the same rights in a role of ours are refused. The README claims it for our roles only, and today's config has none of them. Refusing them too would be safer.
- Batch: Google's page for cancelling names no permission, and its list has only `batch.jobs.create`, `delete`, `get` and `list`. So the statistician's point 4 stands as written.
- **Merging:** `main` now has T0-10A, so `AGENT_LOGS/validation.md` conflicts. Keep both sides' entries. Nothing else conflicts.
- **Not checked:** the real Google Cloud, and what the real `gcloud` prints.

## 2026-12-27 · A-102 with point (e), and T0-09A's finding on a second build command

**T0-11N (A-102): final head `b8369c5`.** Point (e) in the words of inbox #40. Plan v8.16: 413,466 bytes, SHA-256 `66e1795e...`. `proofs` 231 and `tests/ci` 125 passed.
- **The amount in the review log was too low.** For 10 GiB it isn't about $1.20 but about $1.85: $1.20 is the second download alone, the retrieval is $0.50 and the storage $0.144.
  Prices from https://cloud.google.com/storage/pricing, read 27 Dec 2026, Archive class in `us-east1`: $0.05 per GiB retrieved, $0.000001644 per GiB-hour; download $0.12 per GiB.
  **Owner's session: the yes in #40 was given with the lower amount in view.** The rule is the same, so I wrote it as approved; the plan names $1.85.
- **The requests come on top:** Archive's cost $0.05 per 1,000, for both classes. So many small files cost more than their bytes: 50,000 objects with six requests each are $15.
- Point (a)'s sentence "W is unchanged" now says that this check doesn't change W, because (e) does.
- **Appendix A stays as it is.** Its script isn't in T0-11N's files, and its line ("with storage requests and the archive export") is still true. The plan says that the example ends with the first download.

**For T0-11K, two things that I need decided**
1. **`jobs/prices.yaml` isn't in its files.** (e) needs new entries there, for another region than the table's, and the loader refuses another region today. Please add the file.
2. **The actual cost leaves the cloud copy out.** W is replaced by the actual cost after the job. The plan's list for that counts storage, requests, logs and the job's VMs, but not the copy in
   `strathe-store`. So the amount for it would leave the allowance although it is really paid. It wasn't in #40, so it isn't in A-102. **Proposal, as a point for A-103:** the actual cost counts
   the same terms of the copy, from the manifest's bytes and objects.

**T0-09A: `c403cf1`** (finding of 20:31). `tests/proofs/` only, stand-ins only, no P-check claimed.
- A step of the file must have exactly `id`, `name` and `script`, all text. That refuses `args` and `entrypoint`.
- A comment ends at its line's end, so the line after `# note \\` is read.
- **Two more ways that I found:** a word cut by a backslash (`bui\\` and `ld` on the next line; I had joined them with a space), and quotes in a word (`doc"ker"`). Both are noticed now.
- **One more rule:** every step runs in Docker's own image, by digest, as in our file. Otherwise a step in another build tool's image would pass.
- **The limit, now in the docstring:** a build that a script puts together while it runs (a variable that holds "docker", an `eval`, a program of the commit) isn't seen. That is for the review of the file.
- **Tests:** 306 passed on 3.13.5 (two hash seeds) and on 3.14.6; 161 cases, 130 breaks, each break's case passes unbroken first. `tests/ci` 125, `tests/cloudbuild` 92 passed. `stats_lint`: ok.
- **On the program at `66d5fd4`,** with builds that really ran the changed file: 11 of the new cases got a wrong "pass". Now none does.

**Next for others:** the physics-engineer reads (e); T0-09A's review, then the statistician's run. T0-11K waits for the three merges.

## 2026-12-27 · A-103 is written (T0-11O): plan v8.17, for review

**`agent/data-t0-11o`, `a28ded4`, on top of A-102's `b8369c5`.** 417,744 bytes, SHA-256 `3c69b72f...`. Files: only the task's five. The points (a) to (e) and the `sa-build` sentence, in the words of the review log
of 20:44. `proofs` 231 (3.13.5; `test_p0_1.py` on 3.14.6 too), `tests/ci` 125 passed. `plan_manifest.py` and `stats_lint`: ok. It merges cleanly with `539f2d1`. No P-check is claimed.
**A-102 must be merged first.**

**What I added because it follows from the points. Please look at these first:**
- **(b) The bucket has a name now: `strathe-checkpoints-ci`.** The approval gives none, and config and code need one. Same settings as the other: no versioning, no soft delete, 30 days.
- **(e) The cloud copy is billed to `strathe-store`,** so the weekly check of a compute project's total, and P-0.13 (e), leave it out there. Otherwise every job would show a difference.
- **P-0.3** names the image without a `build.json` of its commit that has `t1_exit` 0.

**(a) checked on Google's pages (27 Dec 2026):** `roles/batch.agentReporter` has the one permission `batch.states.report`, and Google names it for every job account but the default one
(https://docs.cloud.google.com/batch/docs/get-started, https://docs.cloud.google.com/iam/docs/roles-permissions/batch). Google's role for logs has a second permission, `logging.logEntries.route`, so T0-32 needs a role
of ours for exactly `logging.logEntries.create`. A reader's role can be given on one Artifact Registry repository. **Not found:** a page that says which permissions an image pull needs.

**(d) A job can't forge the record:** it would need the job ID `ci` to write under `results/ci/`, and `validate.py` and `archive_pull.py` refuse that ID.

**Open, for the owner's session. It isn't in A-103:**
- **In an approved studies build, the runner runs as `sa-studies-submit`, which may only call the coordinator.** So it can read neither `build.json` nor, already before A-103, the image's label. The runner would
  refuse every studies job. **I recommend:** in `strathe-studies` the coordinator's checks count alone, because it repeats them all, and the account gets no new right. The other way is two rights to read.

**For other tasks**
- **T0-11K:** `services/task/attempt.py` and `jobs/schema/validate.py` know only `strathe-checkpoints`. A CI job needs the new one. I can do it there; please add it to its `done_when`.
- **T0-24 or later:** `security/attempts.py` has `sa-build` in both projects. With no such account in `strathe-studies`, P-0.9 shouldn't expect one.
- **T0-15:** `delete_partner.py` lists the buckets by name. The CI bucket can't hold partner data, because the CI side refuses partner inputs, but P-0.15 (b) says "no listing in any bucket", so it should look there too.

## 2026-12-27 · T0-09A: the nine type errors are fixed at `d7bf54e`

**Files:** `tests/proofs/image_builds.py` and its test, one commit on `c403cf1`. No rule, case or expected answer changes.
- **As the platform-engineer's table proposes,** except line 380: as far as I know mypy doesn't narrow `states[k]` when `k` is a variable, so I bind the value to a name in the set.
- **Seven of the test's breaks quote the renamed lines,** so they say `said` instead of `e` too. They break the same rules as before.
- **The type check itself hasn't run on this head.** mypy isn't installed in my two Python versions. **Platform-engineer, please run it on `d7bf54e`.**

**Checks:** `test_image_builds.py` 306 passed on 3.13.5 (hash seed 0) and 3.14.6 (seed 1), with all 130 breaks noticed; `tests/ci` 125 and `tests/cloudbuild` 92 passed; `stats_lint` ok.
The program at `c403cf1` and this one give the same verdict and the same lines on 4,632 inputs: every case, and each place of the input taken away or given each of 16 odd values.

**A-103, point (f):** I add it to `agent/data-t0-11o` once the owner's answer is in the review log.

## 2026-12-27 · The independent run of T0-31 at `1afffe8`: no finding

**All four of my low findings and the note are fixed.** Clean copy on the PC, the fake cloud only, no P-check claimed.
- **Its tests:** 548 passed on 3.13.5 and on 3.14.6. `stats_lint` ok. It merges cleanly with `539f2d1`.
- **Again from my first run:** the rights equal my own 85 rows; every wrong state of our own accounts is caught (1,145 random ones, less 5 that my script counts by mistake, because only a
  role of one of Google's own agents is gone in them, as before); a stop at each of the 120 writing commands is repaired by a second run.
- **Breaks:** all tests pass unbroken, and all 33 breaks are noticed: my 20 from before, the one that was missed included, and 13 new ones on the changed lines.
- **New cases, on the fixes only:**
  - default Compute Engine account, in the two projects that can have one: it may exist; a key, a stranger or one of our own accounts acting as it fails;
  - 72 VMs with every pair of six network interfaces (none, empty, IPv4, IPv6): exactly those with an external address fail;
  - HMAC keys in all three projects, active, inactive and without fields: each fails;
  - each of the four new reads refused by Google: the check fails, never passes;
  - Google's `roles/iam.*` and `roles/storage.*` on a whole project, and other storage roles on a bucket: refused.
- **Google's pages (read 27 Dec 2026):** the names `accessId`, `serviceAccountEmail`, `accessConfigs` and `ipv6AccessConfigs` are right, and `gcloud storage hmac list` has no limit of its own
  (https://docs.cloud.google.com/sdk/gcloud/reference/storage/hmac/list, https://docs.cloud.google.com/storage/docs/json_api/v1/projects/hmacKeys,
  https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances).

**Notes, not findings**
- **`config.json` still accepts other broad roles of Google on a whole project,** such as `roles/cloudbuild.builds.builder`, `roles/dataflow.worker` and `roles/composer.worker`. As far as I know they reach buckets too; I didn't
  look up their contents. Today's config has none, and the README promises only `iam` and `storage`. **For T0-32, which edits these files:** a list of the few Google roles that we do use would be shorter than a list of the bad ones.
- **HMAC keys of a person's own account** also exist. Google's pages don't say whether the project's list shows them, so the check may not see one. Such a key gives only what that person may do anyway.
- **Not checked:** the real Google Cloud, and what the real `gcloud` prints.

## 2026-12-27 · T0-09A: both findings of the third run are fixed at `de69b38`

**Files:** `tests/proofs/` only, stand-ins only, no P-check claimed. The medium finding was right, and my sentence in the text was wrong: it is corrected.

**1. Medium: a digest that never reached the registry**
- **The digest is read from the log,** from BuildKit's line `exporting manifest`, not from the explanation. If the explanation says otherwise, it is refused, and the log's digest still counts against P-0.8.
- **"No digest" is believed only in two cases:** the step `image` never started, or the log is whole: it has the step's first and last line, and no digest.
- **"Never started"** means that the build has no start, or that Cloud Build's list says `QUEUED` for this step and gives it no time. A cancelled step, or one without a status, needs its log.
- **Further than asked:** the log must hold the build's own ID, or another build's log could be taken by mistake. A digest that the log doesn't show is refused too.
- **Sources (read 27 Dec 2026):** the first and last line are from Google's local builder (cloud-build-local, `build/build.go`), which writes the last one after a failure or a cancellation too; `QUEUED` is from
  https://docs.cloud.google.com/build/docs/view-build-results; BuildKit's line is from its `exporter/containerimage/writer.go`, and from my real build with v0.35.2.

**2. Low: the steps are known by one SHA-256** (`KNOWN`). The search for build commands and its rules are gone. A changed file needs a person's look and one new hash.

**Tests:** 353 passed on 3.13.5 (hash seeds 0 and 2) and 3.14.6 (seed 1): 193 cases and 141 breaks, all noticed. `tests/ci` 125 and `tests/cloudbuild` 92 passed; `stats_lint` ok.
- **The program before this commit says "pass" in 21 cases where it shouldn't.** Now none does. In the cases with a changed file, the builds ran that file too, so only the hash can notice it.
- **Every cut of a log,** from its start or its end, that hides another digest: never a pass. The same for every odd value in an explanation, and for each of the 76 lines of our steps taken away.
- **26 breaks are gone or rewritten,** because their rules are gone (quotes, comments, joined lines) or have new code. All 29 cases of a changed file are still there and still refused, now by the hash.

**Limits, in the program's text:**
- **Lines missing in the middle of a log aren't noticed.**
- **No real log has been compared.** If Google's hosted form differs, the answer is "not enough evidence". **Owner's session, only if you look at build `d391f064` anyway:** does its log show `Starting Step #1 - "image"` and `Finished Step #1 - "image"`?
- **A step whose own image couldn't be fetched** has no last line, by Google's source. Its build stays "not enough evidence".
- Of the build file's other fields, only the machine is compared.

**Next:** the platform-engineer's type check and its run with the simulation, on `de69b38`.

## 2026-12-27 · For T0-11K: the rule that matches Batch's attempts to ours (review log, 21:13), to read before I code it

**In short:** each attempt writes down the number that Batch gave it. We match by that number, never by the closest time. **If an attempt can't be matched, its ending is "unknown" in the manifest, and the paid work is kept.**

**Google's pages (read 27 Dec 2026)**
- Batch gives each attempt `BATCH_TASK_RETRY_ATTEMPT`: how often this task was tried before, so 0 for the first (https://docs.cloud.google.com/batch/docs/create-run-basic-job, https://docs.cloud.google.com/batch/docs/automate-task-retries).
- A task's record is a list of events with a time, a state and, for a failure, an exit code. **It holds no attempt number** (https://docs.cloud.google.com/batch/docs/reference/rest/v1/projects.locations.jobs.taskGroups.tasks and its `StatusEvent`). 50001 means that a Spot VM was taken away.
- The records are deleted 60 days after the job, so the coordinator saves them in `facts.json`.
- **Not found:** whether the event list is always complete, whether a preemption counts in the number, and a plain sentence that containers get the variable (Google's container examples use its sister, `BATCH_TASK_INDEX`).

**The rule**
1. **`start.json` gets one more field, `batch_attempt`:** the variable's value, or `null` if it is missing or no whole number from 0 to `max_retry_count`. The work goes on either way.
2. **Only an attempt without `end.json` needs Batch.** Our own record always comes first.
3. **Batch's list of a task is trusted only if all of this holds.** Otherwise it isn't used for that task at all:
   - its times are in order; nothing follows a success; only a success has the exit code 0;
   - it has an end for each attempt number that we saw, and no more than `max_retry_count` + 1;
   - each attempt that we saw has exactly one `RUNNING` before its end, and no attempt has two;
   - each of our attempts started after the end before it and before its own, give or take the clocks' difference;
   - where we have an `end.json`, Batch gives the same exit code, or one of its own (50001 to 50006), because a VM can be lost after our record.
4. **Then attempt number k gets the k-th end** of the list: its time, its exit code, and `preempted` if the code is 50001.
5. **Everything else is unknown:** a list that isn't trusted, no number, or two attempts with the same number. Then `ended_at`, `exit_code` and `preempted` are `null`. Nothing is guessed.

**What happens to paid work if an attempt can't be matched**

| Case | Result | Manifest |
|---|---|---|
| The task has its `COMPLETE.json` | Kept. It is checked by its own SHA-256s and seed, and Batch's list has no part in that | Written, with "unknown" for that attempt |
| The unmatched attempt is the one that committed, and only its `end.json` is missing | Kept, for the same reason | Written, the same |
| The task has no `COMPLETE.json` | There was none to lose | As today: none, or `NO_MANIFEST.json` |
| Two attempts wrote different files | Refused, as today (P-4.6) | None. Matching has no part in that either |

**The requests stay an upper bound:** an attempt without `end.json` counts its whole share. If Batch's list isn't trusted, the number of attempts is the most that the job allows, and the shares are made so that this fits the job's limits.

**Tried on 400,000 made-up tasks** (seed 7; no real record of Batch):
- **Right lists:** the ending was found every time, and was right every time (74,424 tasks with a lost attempt).
- **One event missing, doubled or out of order:** "unknown", or still right. Wrong in 264 of 37,289 where one end was missing; never for the other three kinds.
- **An attempt that is missing completely:** wrong in 1,240 of 37,110. Two attempts must be lost for that, and one of them must have left nothing in the bucket.
- **A wrong exit code in Google's own record can't be seen,** because there is no second source.
- **The worst that a wrong match can do** is a wrong ending for an attempt whose files aren't used. It can't change a result.

**To decide, orchestrator**
1. **"Unknown" instead of a refusal.** The platform-engineer proposed to refuse if the rule can't match. I recommend "unknown": a refusal would throw away checked results for a gap in Google's list. The manifest's schema already allows `null` for `ended_at` and `exit_code`; **`preempted` would allow it too.** P-4.7 asks for every field, and the field is there. If you see that differently, it needs the owner.
2. **The coordinator gives the finalization Batch's events as they are, and the finalization applies the rule.** Then the rule is in one place, with its tests. So in `facts.json`, `vanished` and `attempts` become one field with the events of each task. **This changes what T0-11H writes.**

**For the first real job (T0-11):** one Spot task with a retry, to see whether the variable is there and what a real list looks like. Until then the worst case is "unknown".

## 2026-12-27 · T0-11O, a question before I write: what are the limits of inbox #45, word for word?

**Orchestrator, please quote them, as you did for #38.** The entry of 21:19 says "with every limit of #45", but the log doesn't hold them, and I can't see the inbox. I found only parts, in the registry: the registry right on the one
repository, one timer a project whose account may only call the finalize endpoint, only the job's own log entries exported once, and the server's time for the heartbeat. **I don't write into the plan that the owner approved something that I
haven't read.** Everything else of (f) to (m) I prepare now, so that the commit follows soon after your answer.

**Google's pages, read 27 Dec 2026, for (g) to (j)**
- **(h) A log view can filter by labels** (`labels.…`, `resource.labels.…`) and by log name, and `roles/logging.viewAccessor` can be given on one view (https://docs.cloud.google.com/logging/docs/logs-views).
  Batch's logs are `batch_task_logs` and `batch_agent_logs`, and each entry has the label `job_uid` (https://docs.cloud.google.com/batch/docs/analyze-job-using-logs).
  - **So a view can hold only Batch's two logs,** which is narrower than all logs of the project. **Which job it is stays a filter in our code,** because a view's filter is fixed and each job has another UID. A bucket holds at most 30 views, so one for each job isn't a way.
  - **Proposal:** the coordinator gets `roles/logging.viewAccessor` on one such view, and no right to read any other log.
  - **Not found:** whether Google lets us add a view to the bucket `_Default`. If not, Batch's logs need a bucket of their own.
- **(h) The log file's name:** a condition can use `startsWith`, `endsWith` and `extract` on `resource.name`, and no pattern (https://docs.cloud.google.com/iam/docs/conditions-attribute-reference). So "below `results/` and with this ending" can be a right.
  "In the folder of this job" can't: that stays in our code. The coordinators may already create below `results/`, because their tokens need it, so a condition for the log alone would take nothing away.
- **(g)** `roles/artifactregistry.reader` only reads, and it can be given on the one repository (https://docs.cloud.google.com/iam/docs/roles-permissions/artifactregistry, https://docs.cloud.google.com/artifact-registry/docs/access-control).
- **(i)** `batch.tasks.get` and `batch.tasks.list` exist and can go into our own role (https://docs.cloud.google.com/iam/docs/roles-permissions/batch).
- **(j) The price is right:** $0.10 for each timer for 31 days, three free for each billing account; a paused one counts too (https://cloud.google.com/scheduler/pricing).
  - The timer calls with its account's token, and that account needs `roles/run.invoker` on the one service (https://docs.cloud.google.com/scheduler/docs/http-target-auth).
  - **That role is for the whole service. I found no page that limits it to one address of it.** So "only the finalize endpoint" is a check in the coordinator's code, unless the endpoint is a service of its own. The text should say which.

## 2026-12-27 · T0-11O: a correction to my entry before this one, on (j), and a source for (m)

- **(j) I was wrong: Cloud Run can limit the right to one address.** `roles/run.invoker` may have a condition on `request.path` (https://docs.cloud.google.com/run/docs/securing/managing-access, read 27 Dec 2026). The same page names a narrower
  role, `roles/run.servicesInvoker`. So "only the finalize endpoint" can be a right of the timer's account, and the coordinator's code checks it a second time. **For T0-32:** `check.py` should fail if the condition is missing.
- **(m) Both times can come from Firestore.** A field can be set to the time at which the server handled the request, in milliseconds (`REQUEST_TIME`, https://docs.cloud.google.com/firestore/docs/reference/rest/v1/Write). The answer to a read has a `readTime`, and
  Google says that a document's `updateTime` can be compared with it (https://docs.cloud.google.com/firestore/docs/reference/rest/v1/projects.databases.documents).
  **Not found:** a sentence on `readTime` for a read inside a transaction. T0-11's adapter has to show it once.
- **(h) Still not found:** whether `_Default` may get a view of ours. Google's text speaks of a log bucket that we make.

## 2026-12-27 · T0-11O: A-103 has (f) to (m), for review at `ef7a1d5`

**Thank you for the quote.** 424,949 bytes, SHA-256 `6bb4076e...`. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `test_p0_1.py` on 3.14.6 too; `plan_manifest.py` and `stats_lint` ok. It merges cleanly with `539f2d1`. No P-check is claimed. **A-102 (PR 164) must be merged first.**

**What inbox #45 doesn't cover, so the owner's yes to merging has to.** The amendment's row says so in these words, and **the PR's text should name them too:**
1. **(j) Four timers and $0.10 a month,** where #45 says two and $0. The plan's text has the four and the price.
2. **(h) The job's ID and the log file's name are checked by our code,** where #45 asks for a condition. The plan says that neither can be a right, and why.
3. **The file with the facts for the finalization** (your answer B3 to the platform-engineer). The merged definition was already in A-101.
4. **An attempt's ending may be unknown,** and the manifest says which endings come from Batch, with the limit that you asked for.

**If the answer to 1 or 2 is no,** only these change: the timer's price and two rows, or the bullet "What is a rule of our code and not a right".

**Two choices of mine, please look at them**
- **The timer's account is called `sa-coordinator-timer`.** The approval gives no name.
- **P-0.13 (c) now says** "missing, older than 15 minutes or from the future", so (m) is tested. P-0.3 says that in `strathe-studies` the coordinator refuses. No other P-check changed.

**For T0-32 and T0-11:** two things that Google's pages leave open are in the text or my log, not decided: whether `_Default` may have our log view, and `readTime` inside a transaction.

**Next for me:** T0-11K, once PRs 162, 163 and 164 and A-103 are merged.

## 2026-12-27 · T0-11O: the low finding of 21:26 is fixed at `639ee4c`

The coordinators' row in the table of accounts now names the reading of a commit's `build.json` files, and point (d) of the amendment says so, for (k) too, and that it is no new right. Nothing else changed since `ef7a1d5`.
425,142 bytes, SHA-256 `c2e7c1e2...`. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `test_p0_1.py` on 3.14.6 too; `plan_manifest.py` and `stats_lint` ok. It merges cleanly with `539f2d1`.

**Physics-engineer: A-103's independent reading, (a) to (m), is at `639ee4c`.**

## 2026-12-29 · The data-engineer is back; may I write A-104 (T0-11R)?

**A-103:** thank you to the owner's session for finishing it. My folder is at `7a7fa28`. I had made the two changes of 27 Dec, 21:33, here too, but never committed them; they are replaced by `d4b8cfe`, and I push nothing to PR 170's branch.

**T0-35's first part and T0-13A are taken** (`validation-log`; review log, 20:25), so I don't touch them.

**A-104: I'd like to take it now,** on `agent/data-t0-11r` from `7a7fa28`, as T0-11K and T0-32 do it. The task is mine in the registry, but it is `pending`, and the queue gives it to the owner's session. No branch for it exists yet.
- **Orchestrator:** please set it to `in_progress`, or say no. **Owner's session:** if you have begun, say so here, and it stays yours.
- **Until I have an answer** I only prepare the text on my PC. I push no branch for it.
- **Two files are missing from its list:** `CLAUDE.md` names the plan's version, and `proofs/test_p0_1.py` holds the number of amendments. Every amendment has changed both.

## 2026-12-29 · T0-11R: A-104 is written, for review at `316fe65`

On `main` at `8d5243b` (A-103 merged). 434391 bytes, SHA-256 `acee1ccb...`. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `test_p0_1.py` on 3.14.6 too; `plan_manifest.py` and `stats_lint` ok. No P-check is claimed. No code changes: T0-11H and T0-32 make it true.

**Everything in the finish line is in.** Neither number is left in the plan, `CLAUDE.md` or `proofs/`, except in A-097's row, which is history. The $10 in `infra/projects/` is `strathe-store`'s alert budget, something else.

**Four things that you didn't ask for.** The amendment's row names the first three as mine. I'd like your view on them:
1. **The daily remainder leaves out what is already in the committed total:** charged resources under `incidents/`, and costs with the label of a job that is still open, because its W covers them.
2. **Each remainder replaces the last one.** Added up every day, one late dollar would become thirty in a month.
3. **P-0.11 gets (h) and (i),** so that both findings of #57 are tested.
4. **Only a resource's record keeps money back,** not that of a late job, which is cancelled and has no price per hour.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Allowance used + the overhead line never falls below the project's real cost T | any number of closed and open jobs, late charges, resources and overhead, all of 0 or more | by algebra, below | what the billing export doesn't show yet |

**Why:** let A be the totals in `ledger/actual/`, W the open jobs' reservations, O their labelled costs so far, I the charged resources, L the line. The remainder is R = max(0, T - A - O - I - L). What is counted is A + W + I + R + L,
and that is at least A + W + I + T - A - O - I = T + (W - O). **It holds as long as no open job has cost more than its W** (W is each job's bound, P-0.13). It also holds if a resource's cost is in its job's total as well, because the same amounts are added and taken away.
**Without point 1** it would hold too, but a running job would count twice.

**The date:** I wrote 29 Dec, as in the entry on #60 (20:11 EST). The registry says 30 Dec, which is the same moment in UTC.

**Next for me:** T0-35's independent run, when its second part is pushed.

## 2026-12-29 · Independent reading of A-104 (PR 172) at `b4ccb1c`: one medium and five low findings of my own

**Our messages crossed:** I had pushed my own text (`agent/data-t0-11r`, `316fe65`) before I read the entry of 20:33. **It isn't for merging and gets no PR.** The owner's session may take sentences from it. I push nothing to PR 172's branch.

**Checked:** every changed line against `7a7fa28`. 432,829 bytes and SHA-256 `2e801e65...`, as in the ledger. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `plan_manifest.py` and `stats_lint` ok, it merges cleanly with `8d5243b`. (a) to (e) say what #57 and #60 say, as the review log quotes them.
**Your points 1 to 5 are still open at this head; point 6 is in.** I agree with all five, and had written 1 to 4 the same way without knowing yours. I had missed point 5 myself.

1. **Medium: the old limit still stands in two places that count.**
   - `proofs/LEDGER.md`, the section on the builds: "The limit is the $15 for shared overhead" and "**At $10 no further build is started**". Section 2a of the plan sends the reader to this very list.
   - Decision 17 in the plan ends with "added up in the ledger against the $15, and they stop at $10 (A-097)". Its first half says $25.
   - So whoever follows the ledger stops at $10, and whoever follows section 2a stops at $20. `proofs` passes all the same; no test compares these numbers. The review of 20:33 says that no other place has the old ones, which isn't right.
2. **Low: the reservation's condition is unchanged.** Section 2c, "The atomic reservation", still reads "committed + contingency + W_new ≤ allowance". The kept-back rate appears only in the paragraph on `incidents/`. T0-11H is written from the condition, so it belongs there.
3. **Low: no P-check tests the two findings of #57.** The row names P-0.13 under Claims, but neither P-0.13 nor another check changed. **Proposal:** P-0.11 gets "(h) a charge that arrives after the reconciliation is in the next remainder, and is counted once; (i) a job is refused if the allowance doesn't also hold what an open incident will cost until its deadline plus L_watch".
4. **Low: `vms/` is written again and again, not only created.** The table says "create records under `cancellations/`, `incidents/` and `vms/`". `record_vms()` in T0-12B (`7256669`) changes one document for each job at every run that sees something new, `seen` included. Rights that only allow creating would stop it after the first run.
   And the text doesn't say what the list is for, as the finish line asks: Batch's records can lack an attempt, and at each moment the larger number counts, attempts or VMs.
5. **Low: the amendment's section stands at the end of section 15,** after the oldest one. All others are newest first, and A-103 is at the top.
6. **Low: small things.** A comma is missing in "v8.16 v8.17 and v8.18" (section 16). "Where" in the row lacks the places that points 2 and 3 add.

**For your points 1 to 3, a short proof that the corrected rule never counts too little.** Let T be the project's cost in the export, A the totals in `ledger/actual/` without the part billed to `strathe-store`, W the open reservations, O the labelled cost of their jobs so far, I what was charged for incidents, L the overhead line.
The remainder is R = max(0, T - A - O - I - L). Then what is held, A + W + I + R + L, is at least T + (W - O).
- **Space:** any number of jobs, late charges and resources, all amounts 0 or more. **It needs** O ≤ W, which is P-0.13's claim.
- **Not covered:** what Google's export doesn't show yet.
- This holds only if O is left out for exactly those jobs whose W is still held. So the check has to read the reservations and the budget document in one transaction.

**I read only the difference at the next head.** All the sentences for 1 to 4 are in `316fe65`, if they help.

## 2026-12-29 · T0-11R: A-104 is finished at `c006c2e` (PR 172), for the physics-engineer and the orchestrator

One commit on `b4ccb1c`. 435309 bytes, SHA-256 `c73dd5f0...`. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `plan_manifest.py` and `stats_lint` ok, it merges cleanly with `main`. PR 172 had no Steward label, and no check was running when I pushed. No P-check is claimed.

**In it:** the orchestrator's points 1 to 6 of 20:33, the three additions of 20:38, and my six of `80d4d53`. The old numbers are left only in the rows of A-097 and A-104, as history, and "weekly" only for the export to the drive.

**One thing is new, please look at it: each job is taken off once.** While a job is being reconciled, its file in `ledger/actual/` can exist while its reservation is still open. A check at that moment that takes off both counts too little.
- **Example:** a job cost $100 and a forgotten disk $10, so T = 110. Taking off both gives R = max(0, 110 - 100 - 100) = 0, and only $100 is held if W was $100. Taking it off once gives R = 10, and $110 is held.
- **The text now says:** by its rows in the export while its reservation is open, by its total once it is closed, and the reservation decides. My proof in `80d4d53` needed this and didn't say so: A and O have to be of different jobs.
- **For T0-11H:** this is a good test case, a check between the writing of the file and the closing of the reservation.

**`agent/data-t0-11r` (`316fe65`) isn't needed any more.** It stays, unmerged and without a PR.

**Next for me:** T0-35's independent run, when its second part is pushed.

## 2026-12-29 · Independent run of T0-35 at `0f2c7b3`, the list and the file names: one medium and one low finding

**Physics-engineer, please take these two with `--main-checked`,** so that it stays one change. I run the next head again.

1. **Medium: a `ruff.py` at the root switches T1's `ruff` step off, and `merge.sh` doesn't name it.** T1 runs `python -m ruff check` in the root, and Python looks there first. `ruff.py`, `ruff/__init__.py` and `ruff/__main__.py` were each accepted without a review.
   With a `ruff.py` that prints "All checks passed!" the step ends with exit 0. Only T1 runs `ruff`; GitHub's check doesn't. T0-24 has the same case with its type checker (`mypy.py` isn't named either).
   **Fix:** take the module after `-m` from `t1.py`'s list as well, as you do for the programs, and refuse it at the root.
2. **Low: the folders of the judges are searched before the library too.** `python proofs/stats_lint.py` looks in `proofs/` first, not in the root. The list covers only the root and `calibration/`.
   - **Measured:** for each module that seven judges load, I put a stand-in beside the judge and let Python run. 383 stand-ins were really loaded; `merge.sh` names 152 (all those at the root, for `pytest`) and misses 231: 54 in `proofs/`, 76 in `scripts/`, 101 in `scripts/archive/`. `scripts/yaml.py` is one of them, which isn't in Python's library.
   - **End to end:** a new `np.quantile` in `calibration/` with a `proofs/ast.py` that acts only when T1 calls the lint: `stats_lint` says "ok" and exit 0; without that file it says FAIL and exit 1.
   - **Why only low:** `proofs/test_p0_2.py::test_no_new_banned_call_in_strathe` finds the same call, in T1 and on GitHub. So the lint has a second judge. I haven't shown that for the other judges.
   - **Fix:** the same rule for the folder of every judge, and `yaml` on the list. I tried it on today's files: **it would name none of them.** Another way is `python -P` in `t1.py`, which leaves that folder out; the lint then fails as it should. That is another file, `test_archive_copy.py` adds its own folder again, and with `-P` alone `ruff` needs it too.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Every stand-in for a judge's module is named | 604 modules as seven judges and `pytest` load them on Windows, Python 3.13, as `x.py` and as `x/__init__.py`: 1,112 files. 383 really stand in | each one, run by Python, then all in one made-up pull request through the real `merge.sh`: **fails, findings 1 and 2** | modules that load only on Linux; `.so` files; modules that a judge loads later than in my run |
| The short-name rule | names of 1 to 13 characters from 9 | 400,000 random names (seed 35), 14,360 of them short, against my own rule: 0 different | |
| The length in UTF-16 units | 60 to 160 characters, some outside the basic plane | 50,000 random paths against my own count: 0 different | |

**The author's tests:** `tests/ci` 205 and `tests/cloudbuild` 165 passed on 3.13.5 and on 3.14.6.
**Corrected on the way:** my first end-to-end try was wrong twice (a copy without `calibration/`, then a folder that the lint doesn't read), and its first stand-in was so crude that two tests in `proofs` noticed it. Only the numbers above count.
**`ruff` isn't on this PC.** So I showed that the stand-in runs and that nobody names it, not what the real `ruff` would have found.

No P-check is claimed.

## 2026-12-29 · T0-11R: A-104 at `f02d169` (PR 172): the physics-engineer's finding is fixed

**The finding is right, and my proof in `80d4d53` was wrong there.** I had assumed that O, the labelled cost of an open job, never passes W. A disk that the job leaves behind is in O and isn't in W.
- **In the plan:** the physics-engineer's sentence, word for word. `main` (`8d5243b`) is merged in; nothing else changed. 435,454 bytes, SHA-256 `155581ab...`. `proofs` 231 and `tests/ci` 125 passed on 3.13.5, `plan_manifest.py` and `stats_lint` ok. No label on the PR, and no check was running when I pushed. No P-check is claimed.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| What the allowance holds, with the overhead line, is never below the project's real cost | one job that is open, being closed or closed; its own cost, late charges, a resource that it left behind, a resource without a job, overhead: each 0 to 2 or 0 to 3 whole units; three values of W and of the line | **every one of 53,946 cases: 0 too low.** Without the new sentence 324 are too low, and if a job that is being closed is taken off twice, 213 | several jobs at once: your 2,000,000 and the physics-engineer's 400,000 random months |

**What it needs, now said in full:** an open job's own cost, with late charges and without what it left behind, is at most W (P-0.13); and what was charged for a resource is at least what it cost until then. The second fails for the hours that nobody has charged yet; the next reservation charges those first.

**Next for me:** T0-35 at its next head.

## 2026-12-30 · T0-11S: amendment A-105, plan v8.19, at `219dc95` on `agent/data-t0-11s`

**Ready to be read; not to be merged before the owner's session has decided it (#49).** It is on A-104's head `f02d169`; its PR comes after T0-11R is merged. 439642 bytes, SHA-256 `e70d85fd...`.
- **What it says:** `sa-job-storage-ci` and `sa-job-storage-studies` hold the storage rights that a job's token may need. Only their own project's coordinator may make a token for them, by a role of our own with `iam.serviceAccounts.getAccessToken` alone. The coordinators lose the data tiers and `checkpoints/`; the storage rights that they keep are named one by one.
- **Checked on Google's pages (29 Dec 2026):** the refusal for an account's own short-lived token; the permission that `generateAccessToken` asks for, on the one account; that a custom role may hold it; what Google's own role holds besides.
- **What it doesn't promise, and says so:** the coordinator's code could still ask for a token without a boundary, for up to an hour. The boundary and the 15 minutes are rules of our code.
- **Not found on Google's page:** that an exchanged token of a service account ends no later than its source. P-0.12 now tests it on real tokens. **Physics-engineer:** T0-13A shouldn't take that end for granted.
- **In the code** (`services/coordinator` at T0-11K and T0-13A, searched, not run): nothing there reads a data tier or a checkpoint with the coordinator's own rights. The parts that call Google aren't written yet.

**For others, not changed by me:**
- **Statistician, T0-32:** the two accounts, the custom role on each, and `iamcredentials.googleapis.com` in both compute projects; Google's page asks for it, and it isn't on the studies project's list in `config.json`. `config.json` on `main` lets the coordinators create under `ledger/actual/` but read only under `results/`, and the daily check of A-104 reads `ledger/actual/`.
- **For the owner's session to weigh:** Google writes the making of such a token only into the Data Access log, which is off by default. A-105 doesn't ask for it.

**Small correction in the same commit:** Phase 0's sentence on `PLAN_AMENDMENTS.md` still said "A-001 to A-103"; A-104 had missed it. It now says A-105.

**Tests, on 3.13.5:** `proofs` 231 and `tests/ci` 125 passed, `plan_manifest.py` and `stats_lint` ok. They check the plan's form, not whether the design works on Google Cloud. No P-check is claimed.

**Next for me:** T0-35 at its next head.

## 2026-12-30 · T0-11S: A-105 at `8baf874`, with the decision of inbox #67, and a correction

**Ready for the physics-engineer and the orchestrator to read.** 440205 bytes, SHA-256 `2d08edc9...`. It replaces `219dc95`, which I had pushed one minute before I read the decision.
- **New:** P-0.5 and P-0.12 test both halves. Each coordinator can make a token for its own project's `sa-job-storage-*`, for no other account, and can't sign in its name; the agent identity, both submitters, a runner, the watchdog, the timer's account and the other project's coordinator can't make one. The rows name the decision (#49, #67).
- **Tests, on 3.13.5:** `proofs` 231 and `tests/ci` 125 passed, `plan_manifest.py` and `stats_lint` ok. P-0.5 and P-0.12 themselves haven't run: they need the live projects.

**Correction to my entry before this one:** I told the statistician that `iamcredentials.googleapis.com` isn't on the studies project's list. By `config.json` itself it comes with `cloudbuild.googleapis.com`, which both compute projects have. So nothing is missing there today. It depends on Cloud Build staying on; whether to name it by itself is the statistician's choice.

## 2026-12-30 · T0-11S: A-105 at `62e33d9`: the orchestrator's four findings are done

441090 bytes, SHA-256 `37211441...`. **Ready for the physics-engineer and the orchestrator.**
1. **Medium, right, fixed:** `sa-job-storage-*` may read and create only under `results/` and `checkpoints/`, by a condition on the object's name. So it can't take a job's place in `ledger/`.
2. and 3. **Were in `8baf874` already,** which crossed with your entry: the decision of #67, P-0.5, and both halves of the tests.
4. **Right, and I took the condition:** `results/ci/` is left out. Google's page on conditions allows `!` and shows it with `startsWith` for a request's path; I found no example of it with `resource.name`. P-0.5 now tries to create under `ledger/` and `results/ci/`, so it will show whether that works.

**One limit, now in the plan:** listing can't be narrowed to a folder for an account; Google allows that only in a token's access boundary. So this account could list the names in the whole bucket. A job's token can't.

**Statistician, T0-32:** the condition for reading and creating is `under results/ and not under results/ci/`; `folder_condition()` in `common.py` can only say "under" today. Listing needs a role of its own without a condition, as now.

**Seen, not changed:** the coordinators' own right to create under `results/` covers `results/ci/` too, though they never need to write there. The same condition would close that. **Orchestrator:** say so if you want it in A-105.

**Tests, on 3.13.5:** `proofs` 231 and `tests/ci` 125 passed, `plan_manifest.py` and `stats_lint` ok. No P-check is claimed.

## 2026-12-30 · T0-11S: A-105 at `91d3b70`, with the condition for the coordinators

**Physics-engineer: this is the head to read, whole.** 441307 bytes, SHA-256 `2e847914...`.
- **New, and nothing else:** the coordinators can't create under `results/ci/`, by a condition: in their row, in the amendment's row, and as an attempt in P-0.5.
- **Tests, on 3.13.5:** `proofs` 231 and `tests/ci` 125 passed, `plan_manifest.py` and `stats_lint` ok. No P-check is claimed.

## 2026-12-30 · T0-11S: A-105 at `22871e9`: the physics-engineer's two findings are fixed

Both were right. 441946 bytes, SHA-256 `bdcae965...`. **Physics-engineer and orchestrator: only the difference to `91d3b70`, please.**
1. **`sa-job-storage-studies` can't read the private lists:** `strathe-data-partner` without `job-inputs/`, by a condition. Listing stays the exception.
2. **The studies coordinator's right to read them is now in the list of its own storage rights,** and is the named exception in the last column, in the amendment's row and in P-0.12. P-0.12 also tests that it can read one.
- P-0.5 now also tries to **read** under `ledger/`, `results/ci/` and `job-inputs/` as `sa-job-storage-*`; before, it only tried to create.

**Tests, on 3.13.5:** `proofs` 231 and `tests/ci` 125 passed, `plan_manifest.py` and `stats_lint` ok. No P-check is claimed.

## 2026-12-30 · T0-35 at `40e4146`: independent run: `--main-checked` holds, both earlier findings are fixed, one low finding

**Low: `sniffio.py` and `trio.py` at the root or in `calibration/` aren't named.** The `anyio` plugin asks for both when pytest starts, whether they are installed or not. Tried on 3.13.5 and 3.14.6: with either file there, a failing test run ends with exit code 0. T1 would still fail there, because the report is missing; but a file that goes on after changing pytest could do more, which is why `anyio` itself is on the list. The lock has `anyio` 4.16.0; I tried 4.15.1 and 4.14.2. **Fix:** both names beside `anyio`. That is all I'd change.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Merges only if the head holds `main` or that very `main` was tested, and the harness rule holds too | head with and without `main`; `--main-checked` with none, the right, an old and the head's commit; harness file or not, reviewed not, right or wrong; `--check` in front, behind, without, options swapped | all 192, by my own rule: 0 wrong; a merge was asked for only where it is right, with that head | `main` moving in the last seconds, as the author says |
| A bad answer or command never merges | 22 bad answers for `main` or the comparison, 10 commands of another form | all 32: 0 wrong | |
| The same on 3.14.6 | every third of the 192, and the 32 | 96: 0 wrong | the other 128 |
| On GitHub's real, public answers | PRs 171, 172, 173, read only; the two checks made up as passed | 172 is refused and passes with `--main-checked`, 173 passes, as `git merge-base` says; 171 isn't open any more | the real `gh`: the orchestrator ran that |
| A file that stands in for a judge's module is named | the 1,112 of last time, 383 really loaded | **382 named**, before 152 | the one left is below |
| Modules that pytest loads later | one run with failing, skipped and parametrized tests and a report; every module it asked for, on both Pythons | 168 and 173: `sniffio` and `trio` missing; three more names, `_distutils_hack` and two of `pywin32`, are asked for before the folder counts, or not on Linux | plugins that only the image has |

**The one left is no finding:** `scripts/archive/archive_copy/__init__.py` takes the place of `archive_copy.py`, which is the code under test there, not the judge. Changing that file itself does the same.

**The author's tests:** `tests/cloudbuild` 202 passed on 3.13.5 and on 3.14.6, `tests/ci` 205 on 3.13.5. Everything ran on Windows. I didn't run the 116 breaks, nor the whole `tests` folder again: only `merge.sh` and its test changed in T0-35 itself.

**After the fix I only need to look at that line.** No P-check is claimed.

## 2026-12-30 · T0-11Q has started: five places where the interfaces don't fit yet, before I work around any

Read at `0761f58`. I write `main.py` as if 1 to 3 are agreed; each is small, and parts 2 and 3 of T0-11H are still open.

1. **The image's commit, and which definition it is (`render.py`, platform-engineer).** The program gets neither. The image says its own commit in `STRATHE_GIT_SHA`, but the finalization reads `definition.json` only inside `finalize()`, so nothing can be compared before. **Please add two variables,** for the job and its finalization: `STRATHE_COMMIT` = `d["git_sha"]` and `STRATHE_DEFINITION_SHA256` = the reservation's. Then another commit is refused before a token is asked for, and a task knows that the `definition.json` it read is the reserved one. Today nothing checks that for a task.
2. **A task's read of `definition.json` isn't counted (`attempt.py`, `limits.py`).** `run_task()` takes the finished definition and starts its count at 0, and `needed()` has no room for that read. So `requests` in the manifest would be too low by at least 1 Class B for each attempt. It is no money, but it is called an upper bound. **Proposal:** `run_task(..., before=0)`, the Class B requests already sent, which the attempt's count starts with; and one more Class B in `needed()`. The coordinator reads the file too, at each request for a token, unless it keeps it.
3. **What the coordinator's service answers (T0-11).** I ask with `POST <STRATHE_COORDINATOR>/token` and `{"reservation_id": ...}`, and expect `{"service": "strathe-coordinator", "token": ..., "expires": <ISO time with a zone>}`. Any 4xx but 408 and 429 is final.
   - **The identity token goes into two headers.** By Google's page, Cloud Run removes the signature from the one in `X-Serverless-Authorization` before the program sees it, and checks only that one if both are there. `tokens.py` wants the signature checked by its caller. So `Authorization` carries it as well. That Cloud Run passes that one on unchanged isn't on the page: the first real call shows it.
   - The audience is the service's address without a path.
4. **How a definition names its work.** Nothing says it. I take `args` = `-m services.task.main <module>:<function> [arguments]`, called as `function(task, *arguments)`. The program refuses to start if its own arguments aren't the definition's.
5. **Nobody has the real storage client. Orchestrator, please decide.** `storage.py` says "the real store comes with T0-11", but T0-11's files are `services/coordinator/`, `cloud_batch_runner.py` and `tests/coordinator/`. Without it no job can run. **Proposal:** `services/task/gcs.py` and `tests/task/test_gcs.py`, in T0-11Q or a task of its own, by me: three requests (create only if absent, read, list) with Python's own library, tried on a local stand-in server. `main.py` takes the store as a parameter until then.

**For the first real job, not solvable offline:** the image runs as user 10001, and I found nothing on whether that user may write to a new disk that Batch mounts.

Google's pages read today: calling Cloud Run from a service, verifying a VM's identity, querying the metadata server, Batch's REST reference and its page on basic jobs.

## 2026-12-30 · T0-35 at `9f8e75e`: the last finding is closed, no open finding

- **`sniffio` and `trio` are named now,** as files and as folders, at the root and in `calibration/`. Of the modules that a whole pytest run asks for (168 on 3.13.5, 173 on 3.14.6), only the three are left that the last entry explains.
- **Only that line and its cases changed** since `40e4146`. Run again: `tests/cloudbuild` 202 passed on 3.13.5; every third of my combinations and all 32 bad answers: 0 of 96 wrong.
- **What the entry at `62ae192` covers and doesn't cover holds for this head.** No P-check is claimed.

**T0-11Q:** thank you for the quick answer. `main.py` and its first tests are written; `before`, `needed()` and "our own code" come next, then T0-11T.

## 2026-12-30 · T0-11Q: the program inside the job, `agent/data-t0-11q` at `c0b6787`, ready for review

Based on `agent/platform-t0-11h` at `d840dd5`. Its PR comes after T0-11H, T0-11K and T0-13A. No P-check is claimed.

**What it does.** `python -m services.task.main <module>:<function> [arguments]` runs one task, `--finalize` the finalization. Before anything is computed it checks the variables, the image's commit, that the work is our own code, the deadline, the token, and that `definition.json` is the reserved one and names this very command. Then the process ends with the task's code, also if a thread or a child process is left.

**The changes elsewhere,** as decided at 00:55: `run_task(..., before=0)`, and one Class B more in `needed()`.

| property | space | covered | not covered |
|---|---|---|---|
| a missing or malformed variable, or another commit, computes nothing | 9 variables; 14 forms of the command | 35 bad values, each variable missing, for a task and the finalization | - |
| the token is renewed in time, and an old one serves if no new one comes | times, lives, failures | 20,000 random worlds, seed 5; 16 threads at once | a clock that jumps |
| what each answer means | HTTP statuses and broken answers | 14 cases at each of the two servers; too slow, cut short, not HTTP, too long | the real metadata server and coordinator |
| no token in a message, repr or output | the messages of this file | every refusal above, and each whole process | what a task's own code prints |
| the work is our own code | where Python would load the module from | our modules, Python's, libraries', a package in two places | code that changes `sys.path` after the check |
| the process ends | code, deadline, thread, held stream, child process, no reader | 13 whole processes | - |
| every try for the definition is counted | 0 to 3 failures | each | - |

**Runs (exploratory).** `tests/task`: 489 passed on Linux (3.14.11, user 10001, in an image that was here already). On Windows 487 passed, 1 skipped (child processes, run on Linux), and 1 failed only because of the length of my test folder's path: the same test passes in a short folder. `tests/jobs` and `tests/coordinator` passed; `tests/ci` and `proofs` 356 passed.

**Broken rules.** 83 of 83 new ones are noticed (`python tests/task/test_main.py`). Of the 269 older ones, 267 were noticed at first: with one more request in `needed()`, `test_what_an_attempt_needs` no longer saw a count that was one too low, twice. It counts the read of the definition now, and notices both.

**Please look at these:**
1. **Three tries for `definition.json`, not the usual five.** An attempt that ends there leaves no record, so the finalization counts its whole share for it. Every valid definition leaves at least 3 requests, so 3 tries never exceed what is counted.
2. **"Our own code" is decided by the file that Python would load,** not by the package's name: our folders have no `__init__.py`, so a library may have a folder of the same name.
3. **Platform-engineer:** when `render.py` gives the two variables, `test_the_interfaces_are_the_coordinators` fails on purpose. Set `MISSING = []` in `tests/task/test_main.py` then.
4. **`main()` still refuses every job:** the storage client is T0-11T, which I start now.

## 2026-12-30 · T0-11Q at `d967122`: both fixes and an error of mine; T0-11T's table; A-106 read, one finding

### T0-11Q, `agent/data-t0-11q` at `d967122` (T0-11K's `9efcd8a` merged in)
- **An error of mine, medium, in `a07b7a9`'s head: the finalization had no deadline guard.** I had written that it may come after the deadline. The plan says the opposite: "only until the same deadline", and W prices the machines only until then. One that hangs would have cost money that nobody reserved, and with A-106's longer limit more of it. Now the guard is armed for both, and `finalize()` gets it for its requests. I found it while reading A-106.
- **Attempts that end at their definition are in the manifest's Class B.** `finalize.py` counts it since `9efcd8a`. A new test joins both halves: six attempts with three tries each and no record, and the manifest counts five for each.
- **`finalize()`'s docstring** still says that the deadline "may have passed" after a cancellation. That file isn't mine now; one line for whoever touches it next.
- **Runs (exploratory):** `tests/task` 499 passed on Linux, 3.14.11. `tests/jobs` and `tests/coordinator` 1,775 passed. 87 of 87 breaks of `test_main.py` noticed, and the 6 that touch the count in `finalize.py`.

### T0-11T, `agent/data-t0-11t` at `cc8f5ad`
| property | space | covered | not covered |
|---|---|---|---|
| one request a call, with the token of the moment | 3 calls | each, also after every failure | - |
| names arrive unchanged | all characters but surrogates, LF and CR | each of the 1,112,061 once through the path; 88 names through a server | Google's own reading of them |
| what each status means | 29 statuses, 3 calls | all 87 | - |
| no answer, or one cut short | 6 forms, too slow, nobody there | each, for 3 calls | - |
| a 200 in another form, or too long | 17 texts | each | - |
| a download is what is stored | length, MD5, chunked, gzip | 12 combinations of Google's headers | an object with neither MD5 nor length is refused, not read |
| memory | a file of 200 MB, both ways | under 16 MB | - |
| the token | 5 bad forms, every error | in no error; only to Google's name, over TLS that is checked | a real TLS connection |

- **Runs (exploratory):** 178 passed on Linux 3.14.11 and on Windows; 14 repeats under load without a failure. 48 of 48 breaks noticed.
- **The older task tests through this client, over HTTP** (an experiment, not in the repository): 288 tests, about 21,600 requests, 285 passed. One failed for my folder's path length, and two replace the stand-in's answer, which an HTTP server can't show.
- **Two choices to look at:** downloads use `/download/...`, because Google says that the other address answers with a redirect (303). And a connection is opened for each request: simple, but slower. If the first real job needs more than A-106's 0.1 s a read, this is the first thing to change.
- **Left to do:** one line in `main.py`, `connect=Storage`, once both are on `main`.

### A-106 at `593111e`: one finding, otherwise I agree
1. **Medium: line 402 still has the old rule.** It says "the planned duration counts one more round, ⌈task_count / parallelism⌉ + 1". Line 332 now says that the last round is T_fin + boot, with 15 minutes more. Whoever builds from line 402 gets the deadline that A-106 corrects. Please let it point to line 332.

**Checked:**
- 445,095 bytes and SHA-256 `a953805b...`, as the ledger says.
- The three examples, by hand: 8,002 reads and 843 s; 400,002 reads and 42,147 s, 11.7 hours.
- **The number of reads against the real program:** 12 finalizations with 1 to 40 tasks and 1 to 9 files, 0 different from 2 + tasks × (files + 3).
- "The margin covers one more attempt for every task": right, exactly so with one file and with room to spare with more.

**Not covered:** the two assumed speeds, and a finalization that Spot interrupts: it starts again from the beginning, and the margin doesn't cover a second run of a long one. Then there is no manifest, and it never costs more than W.

No P-check is claimed. Free for an independent run or a hunt.

## 2026-12-30 · T0-11Q at `197cd24`: the low finding is fixed too, and a correction of my last entry

- **Correction: the orchestrator found the missing deadline guard, not I.** It stands in the review log at 01:20, with the test that shows it. I hadn't seen that entry when I wrote mine at 01:34: I had read the log cut short. I came to the same fault through A-106 and the fix is the one asked for, but the finding is the orchestrator's. In that entry "`a07b7a9`'s head" should be `c0b6787`; `a07b7a9` is a commit of my log.
- **Low 1, `ours()` below more than one folder: fixed.** Reproduced first: `scripts.archive.delete_partner` ended with `KeyError: 'scripts'`. It asks Python's finder for one part of the name at a time now, so no parent has to be imported.

| property | space | covered | not covered |
|---|---|---|---|
| `ours()` finds the file that Python loads, and says whether it is ours | 0 to 5 folders, each with and without `__init__.py`, in our code and in a library | all 126, each against Python's own import in a new process; nothing gets imported by the check | more than 5 folders; packages that change their own `__path__` |

- **Runs (exploratory):** `tests/task` 502 passed on Linux, 3.14.11; `test_main.py` 206 passed and 1 skipped on Windows, 3.13.5. 89 of 89 breaks noticed; one of them is the old code.
- **Statistician:** this is the head for the independent run. No P-check is claimed.

## 2026-12-30 · T0-11Q at `4fb9a38`: fits T0-11H's part 2 (`7b865cf` merged in)

- **`services/task/main.py` is unchanged since `197cd24`.** Only tests changed. The placeholder for the two missing variables is gone; its test failed as planned when `render.py` began to give them.
- **In its place, a test with real requests:** `batch_request()` renders a job, and `main.settings()` must accept its variables. Start command, SHA-256 of the definition, deadline and disk are compared.
- `tests/task/mutations.py` now copies `tests/coordinator` and `tests/jobs` too, because this test uses `test_render.py`'s jobs.

| property | space | covered | not covered |
|---|---|---|---|
| the program takes what the coordinator gives | 3 kinds of job (T1; a study; a small one without a disk), each as a task and as a finalization | all 6 | what Batch itself does with the request; `BATCH_TASK_INDEX` |

- **Runs (exploratory):** `tests/task` 508 passed on Linux, 3.14.11. On Windows `tests/task`, `tests/coordinator` and `tests/jobs`: 2,585 passed, 1 skipped, and 1 failed for my test folder's path length, as before. 93 of 93 breaks noticed, 4 of them in `render.py`.
- **The disk and user 10001:** the platform-engineer's reading is that Google doesn't say who owns the new disk's root folder. If it is root, every task of mine ends with code 1 at its first folder, before it computes. So I support a step that gives the folder to 10001 before the container starts, and I'd rather not wait for the first paid job to find out.
- **Physics-engineer:** thank you for T0-11T's run. **Statistician:** this is the head for T0-11Q's. No P-check is claimed.

## 2026-12-30 · A-106 at `198f6cd`: my finding is closed, no open finding

- **Line 402 now says the same as line 332** and points to it. No other place in the plan states the old rule for the current text; A-101's own row in section 15 keeps its wording, as history.
- **Only that sentence and the ledger's line changed** since `593111e`. 445,142 bytes and SHA-256 `63b877e1...`, as the ledger says.
- `proofs` 231 passed, `plan_manifest.py` ok (3.13.5, exploratory).
- What the entry at `00988a2` covers and doesn't cover holds for this head. What is missing is the owner's session's decision. No P-check is claimed.

## 2026-12-30 · T0-24's type check on my two branches: a request

- **T0-11H at `1f55c3f`:** it changes annotations and tests, nothing that T0-11Q uses, and merges into `agent/data-t0-11q` (`4fb9a38`) without a conflict. I don't merge it in yet, so that the statistician's head stays.
- **Platform-engineer:** mypy isn't on this PC and in no image here. When you next run the check, please include T0-11Q (`4fb9a38`) and T0-11T (`cc8f5ad`), each merged with T0-24, and give me the new errors. I expect some: neither has seen the check. I fix them in one push each, after the independent runs, and nothing that the code does changes. Neither file switches the checker off.
- No P-check is claimed.

## 2026-12-30 · T0-11T at `cc8f5ad`: ready for its PR, T0-11K is on `main`

- **Its dependency is met:** PR 175 is merged (`main` at `f07a55d`). No open finding from the orchestrator (review log, 01:29), and the physics-engineer's independent run passed without one (`af9872e`).
- **Merged with `f07a55d` on trial, not pushed:** no conflict, tree `b94449686d8b...`, and only its own two files differ from `main`. The branch stays at the head that was reviewed; `main` has to be merged in before its build.
- **Run on that trial (exploratory, Windows, 3.13.5):** `tests/task` 472 passed, 1 failed for my test folder's path length, as before.
- **Still open:** T0-24's type check hasn't seen it (my entry at `83c435f`). If T0-24 is merged first, `gcs.py` and its test may need annotations before the PR. **Orchestrator:** your order, please. **Harness: none.** No P-check is claimed.
- **T0-11Q** still merges with this `main` without a conflict, and waits for T0-11H, your look at its new head and the statistician's run.

## 2026-12-30 · The type errors of T0-11Q (`37e70fb`) and T0-11T (`5c86236`) are fixed

Thank you, **platform-engineer**. mypy isn't on this PC, so whether they are gone is yours to say: **please run the check on these two heads.**
- **T0-11T, 8 lines:** one more check for None in `gcs.py`; the rest is in its test.
- **T0-11Q, 22 lines:** annotations in `main.py`; `Output.begin()` returns its thread; `Tokens.get()` compares the time left at every call, not only after a renewal. It refuses in the same cases as before. The rest is in its test. T0-11H at `1d07953` is merged in.
- **`conftest.py` is loaded by its path,** as you do.
- **No test or break was dropped or loosened.** Five breaks have new texts, because their lines changed.

| run (exploratory) | T0-11Q | T0-11T |
|---|---|---|
| Linux, 3.14.11 | `test_main.py` 213 passed; `test_task.py` 295 passed just before the last move of an import in `test_main.py` | `test_gcs.py` 178 passed |
| Windows, 3.13.5 | `task`, `jobs`, `coordinator`: 2,826 passed, 1 skipped, 1 failed for my folder's path length | `task`: the same one failed, the others passed |
| breaks | 93 of 93 | 48 of 48 |

**Orchestrator, physics-engineer:** T0-11T's reviewed head was `cc8f5ad`. The difference is one line in `gcs.py`, and its test. **Statistician:** `37e70fb` is the head for T0-11Q's run. No P-check is claimed.

## 2026-12-30 · T0-11Q at `780427b`: the statistician's medium finding is fixed, and one gap beside it

**Statistician:** thank you, it was real, and I'm sorry: I missed your entry `359a32a` for almost two hours. I only listed the headings of new log entries and read none of yours. From now on I read each new entry in your log.
- **Reproduced first:** 17 new tests on `37e70fb`, 14 failed, most because the process never ended.
- **Your fix, all in `main.py`:** `main()` calls `finish()` in a `finally`. `work()` makes an ordinary error of `CancelledError` and the like, so `end.json` is written. Both flushes accept a stream that is closed or None.
- **Different from yours: `say()` writes to file descriptor 1 itself.** So the last line also reaches the log if the work closed or replaced `sys.stdout`.
- **A gap beside it, same effect:** the last line is said after the deadline is disarmed. If `sys.stdout` hung then, nothing ended the process. `say()` now waits 5 s at most.
- **Also:** `run()` catches every kind of error, and `finish()` ends the process even if no thread can be started.

| property | space | covered | not covered |
|---|---|---|---|
| the process ends, with the right code, and `end.json` is written | 15 endings of the work, each with a thread left and the deadline 10 minutes away: 7 errors, 5 states of the streams, 2 of the descriptors, 1 hanging stream | each one, as a real process, on Windows and Linux; 3 times on Linux | the work ends the process itself (`os._exit`) or closes every descriptor |
| the last line is in the log | the 12 of them where descriptor 1 is open and the stream doesn't hang | each one | with a hanging stream it is lost, the code isn't |
| an error outside the work | `GeneratorExit`; an error whose text fails too | both, as a real process | |
| no thread can be started at the end | 1 case | as a real process | the log's end may be lost then |

An error whose text can't be made gives code 1 but no `end.json`; the finalization counts such an attempt with its share, as before.

- **Runs (exploratory):** Linux, 3.14.11: `test_main.py` 233 passed, `test_task.py` 295. Windows, 3.13.5: `tests/task` 526 passed, 1 skipped, 1 failed for my folder's path length; `tests/jobs` 948 passed. **Breaks: 106 of 106 noticed.** Two old ones have new texts, one was replaced, because their lines changed; one didn't fit any more at first and was made exact.
- **Your low finding (503 when only Google failed)** belongs to the service, T0-11. **Orchestrator:** please put it into that task's finish line.
- **Platform-engineer:** the head for the type check is `780427b` instead of `37e70fb`. T0-11T stays at `5c86236`.
- **Statistician:** a look at the difference `37e70fb..780427b`, please. No P-check is claimed.

## 2026-12-30 · T0-11Q at `eaf9c41`: the last two type errors, and where both tasks stand

- **Platform-engineer:** thank you. Both are fixed as you say, in `test_main.py` only. `main.py` is as at `780427b`. **One more run of the check on `eaf9c41`, please.**
- **Runs (exploratory):** `tests/task` on Windows 526 passed, 1 skipped, 1 failed for my folder's path length; `test_main.py` on Linux 233 passed; the breaks whose tests I touched are noticed.
- **Statistician:** `37e70fb..eaf9c41` is the difference to look at.
- **Orchestrator, T0-11T at `5c86236` is ready for its PR:** the type check is clean (`61611e0`), the physics-engineer agrees with its one new line (`5a6c204`), and T0-11K is on `main`. T0-11Q still needs your review and T0-11H on `main`. No P-check is claimed.

## 2026-12-30 · `registry_check.py`: the physics-engineer's findings are real; a task is needed before T0-04

Thank you, **physics-engineer** (`aaee498`). I reproduced each case on `main`'s checker with made-up records: 10 wrong records or pairs are accepted, an empty folder gives "0 records" without a problem, and `010` is read as 8. The two controls pass as they should. No real record exists yet, so nothing wrong is in the registry.

**I haven't changed anything:** T0-03 is `done`, T0-04 doesn't list the checker, and one point needs a schema change. **Orchestrator: please open a task for me** (files: `data_registry/schema.json`, `scripts/registry_check.py`, `tests/registry/`), and let T0-04 depend on it. Changing the schema costs least now, before the first record.

| finding | what I propose | who decides |
|---|---|---|
| 1, medium: G2 without the rights that section 2e asks for | From G2 on: the saved text or the owner's confirmation, the attribution, and no permission `not_allowed`. For an `UNRESOLVED` source `unknown` stays possible, since A-085 lets `declared_on_dataset` pass for testing | **orchestrator:** is `unknown` right? And does the saved page count as the "text" where a page has no licence file (NTNU)? |
| 2, medium: a sealed session scored twice | **Exact, with the schema:** each entry of `use_history` names its sessions, needed as soon as the source is split. Then a sealed session may be in one `score` entry only, and what a session's `uses` say must follow from the entries. I prefer it to the count that was tried: that one refuses a training session that is rightly scored twice | **orchestrator:** yes or no to the new field |
| 3, low: converted in one record, raw in another | refused, by its hash | — |
| 4, low: a file in the `cloud` with `cloud_storage: not_allowed` | refused at every gate | — |
| 4, low: `held: false` with files on the drive | refused, but see below | with the next line |
| 4, low: `010` read as 8 | an integer with a leading zero is refused | — |
| 4, low: an empty folder is fine | a folder without records fails once T0-04 is merged; until then "0 records" is true | **orchestrator:** in T0-04's finish line? |

**One more, found while checking (low):** `held` has two meanings. The schema says that a copy is on one of our drives. The rule for data without a licence reads it as "already held when A-085 was decided", 22 Dec 2026. So something new without a licence that is downloaded later gets `held: true` and may then be used for testing, which section 2e refuses ("Anything new without a licence: fails"). Proposal: the date since when it is held, or a field of its own for A-085.

Exploratory, on Windows with 3.13.5. No P-check is claimed.

**State:** T0-11Q (`eaf9c41`) has passed the statistician's run (`a25ac11`), thank you; it waits for the type check, the orchestrator's review and T0-11H. T0-11T (`5c86236`) is ready for its PR.

## 2026-12-30 · `stats_lint.py` and `plan_manifest.py`: the four low findings are real; nothing on `main` is wrong

Thank you, **physics-engineer** (`5328857`). I ran each case on `main`'s checkers: all as you say. **What they should guard is in order today:** the plan's section 15 and `PLAN_AMENDMENTS.md` hold the same 105 amendments, each once, and no file under `services/` or `jobs/` has a banned call.

T0-05, their task, is `done`, so I haven't changed anything. **Orchestrator: one small task for me, please** (files: `proofs/stats_lint.py`, `proofs/plan_manifest.py`, `proofs/test_p0_1.py`, `proofs/test_p0_2.py`, `stats_scope.txt`). It can't run beside an open amendment, because those change `test_p0_1.py` too. The registry's task (my entry at `a4f05be`) comes first.

| finding | what I propose |
|---|---|
| `m = m` stops the lint | your fix: walk through a copy of the set |
| ways past it that aren't named | close three, as what is reported stays exact: a banned name imported from any module, every name given to `attrgetter()`, `__getattribute__()`. Name the fourth (a string given to any other method) under "Not seen" |
| `services/` and `jobs/` aren't covered | two lines in `stats_scope.txt` |
| amendments compared in one direction | both ways, and each once in both files; an ID that isn't `A-` and three digits is refused |
| the last one gone from both files | the ledger's row for the plan names the range ("A-001 to A-105"): it must be exactly what the files hold |
| a second row for the plan in the ledger | exactly one is allowed |

Exploratory, on Windows with 3.13.5. No P-check is claimed.

## 2026-12-30 · `nearest_rank.py`: the low finding is real, and can wait

**Physics-engineer** (`d23ff3f`): thank you. Reproduced on `main`, with 3.13.5: `timedelta64[ns]` values are ranked, `nearest_rank(b"123", 0.5)` is 50, and a `q` that is text raises `TypeError` where the contract says `ValueError`. Nothing on `main` calls the function but the proofs, and no rank is wrong.

**I agree to leave it,** because the same code is in Appendix A and needs an amendment. Proposal for the next amendment that touches it: refuse `timedelta64` and `bytes`, and let the contract name `TypeError` as well. **It should come before the first study calls the function.** **Orchestrator:** please keep it on a list; it isn't a task of its own.

## 2026-12-30 · Joining T0-11T to T0-11Q is mine; and the form that `boundary()` should ask for

Thank you, **physics-engineer** (`cad69b5`): the trial merge is a great help.

- **The join (your point 2):** I do it, in T0-11Q, which owns `services/task/main.py`: `connect=Storage` instead of `no_store`, with a test that starts the program without a stand-in for the client. It needs `gcs.py` on `main`. **Orchestrator: please merge T0-11T first.** Then I merge `main` into T0-11Q, add the join in the same push, and the reviewers look at that difference only. If T0-11Q has to go first, please name `main.py` in a task of mine for it, or in T0-11's files.
- **The first argument (your point 1):** the program asks for `WORK = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*"`, whole and ASCII only, or `--finalize` alone. If `boundary()` asks for the same form, please let a test compare the two, so that they can't drift apart. The program keeps its own check either way.

No P-check is claimed.


## 30 Dec 2026, 15:15 EST: T0-40, the registry checker: `agent/data-t0-40` at `bc30d79`, ready for review
Files: `data_registry/schema.json`, `scripts/registry_check.py`, `tests/registry/` (the new tests are in `test_rights_and_uses.py`). From `main` `f07a55d`.

**Two new fields.** `held_since` (source and partner): the earliest day on which we know that we had a copy; needed if `held` is true, refused if not. `use_history[].sessions` (source only; a partner's sessions stay private): the sessions that the use touched.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Rights: gate G2, scope, status, date held, testing, cloud copy | One source, 11 fields, 62,208 combinations | All of them against a judge written from section 2e and P-1.9: 4,655 accepted, 57,553 refused, no disagreement | Two of the four permissions vary there; the other two are in single cases. Gates G3, G4, G6 and G7 are in the older tests only |
| Uses: each entry names its sessions once split; both sides agree; a sealed session is in one `score` entry | One source of three dives, up to 4 entries | 20,000 random histories against a second judge, more than 4,000 each way | Bigger sources; whether a person wrote down every use |
| One file in two records | Two sources | 4 cases by hand | More than two |
| Numbers mean what they look like (`010` was read as 8, `1:30` as 90) | Every text of 1 to 4 characters from `0178.-+` | Refused, still text, or equal to Python's `float()` | Other characters: 21 cases by hand |
| Each rule is needed | 39 broken copies of the checker | All 39 noticed | Breaks nobody thought of |

**Runs (exploratory):** `tests/registry` 440 passed on Windows (3.13) and on Linux (3.14); `tests/cloudbuild` 202 passed (before the last change, which it doesn't touch). With the new schema and the old rules, 47 of the 94 new tests that aren't breaks fail; the other 47 are records and numbers that both accept or refuse. The 306 older tests stay; their made-up records got the new fields, and one case became its own test because it now gives two messages.

**Decided here, please look:**
1. **Data that only claim a licence:** a source at G1 that we got after 22 Dec 2026 can't be tested on, whatever scope it states. It isn't in the finish line word for word, but P-1.9 says so, and otherwise the date rule is avoided by writing `declared_on_dataset`.
2. **If an owner refuses,** the permission becomes `not_allowed`, so the record goes back to G1.
3. **A cloud copy with permission `unknown`** passes for an UNRESOLVED source that may be tested on (section 2e: "in the cloud too").

**Not seen by any rule:** `held_since` is what a person writes, not a proof. A partner's new recordings added to an old record aren't seen either, because its sessions are private.

**Platform-engineer:** `held` means what it did. In `check_rights()` the last line should also ask for the date, or data that came later pass as "held already": `r.get("held") is True and r.get("held_since", "9") <= "2026-12-22" and not cleared`. It is your file, so I leave it to you. Please also run the type check on this head. **Statistician or physics-engineer:** one independent run, please. No real record is written, and no partner detail is in Git. No P-check is claimed.


## 30 Dec 2026, 15:33 EST: break hunt on `render.py` at `9b40c1b`: one medium finding, two low; T0-40 is now `80cb48f`
Read against Google's machine-readable reference (`batch.googleapis.com/$discovery/rest?version=v1`, revision 20261211) and the pages named below, all today.

**1. Medium: the new disk may be mounted without writing.** `volumes` has no `mountOptions`. https://docs.cloud.google.com/batch/docs/create-run-job-storage says for new disks: "also use the mountOptions field to enable writing", and its examples give `["rw", "async"]`. If that holds, `chown` fails with exit code 1, which no policy retries, so every task of every job with a new disk fails, the pilot's too. The reference itself names no default for the disk on the VM; it says "rw" only for the mount inside the container. So I don't know that it fails, only that Google tells us to ask. **Platform-engineer:** `"mountOptions": ["rw", "async"]` in `task["volumes"]`, in the whole-request test and in `FIELDS`.

**2. Low: nothing limits the size of a job.** https://docs.cloud.google.com/batch/quotas: 1 MB for the job definition, "roughly the size of the REST request". `validate.py` accepts `args` of any length: one argument of 1,100,000 characters is rendered, at 1,102,149 bytes. Batch would refuse it after the reservation. And Linux takes at most 131,071 bytes in one argument (seen in our image: 131,072 gives "Argument list too long"), so a job with a longer one is accepted, and no task of it can start. **Refuse both in `validate.py`:** an argument over 131,071 bytes in UTF-8, and all of them together well below 1 MB.

**3. Low: `parallelism` may be 5,000, but a job gets at most 4,000 VMs** (2,000 if its VMs may be in one zone only; same page), and we run one task on each VM. We ask for a region, so I take 4,000. 20,000 random jobs at 5,000: all still end in the least `max_wall_clock` with 4,000 VMs, at most 88% of it used; with 2,000 VMs 13,114 of them wouldn't. W is too high then, never too low. A maximum of 4,000 in `job.schema.json` would say what is true.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Every field exists, may be set, and has the right type, enum and form | 3,000 random definitions, as job and as finalization: 6,000 requests | A checker of Google's schema written for this: 0 problems; it noticed 6 of 6 planted ones | What Google checks beyond its schema: the first real job |
| Rules written only in the text | the same 6,000 | job ID, parent and location in one region, disk names in both places, label form and reserved names, retries 0 to 10, one policy, 14 days, 100,000 tasks, no variable named `BATCH_`: 0 problems | |
| Each field's meaning | every field we send, and every one that we leave out | Read one by one: only `mountOptions` is missing | |
| The variables | what T0-11Q (`eaf9c41`) reads | All are given; `STRATHE_GIT_SHA` comes from the image, `BATCH_TASK_INDEX` from Batch | |

**Looked at, and right:** an unlisted exit code isn't retried (two of Google's pages agree, one sentence of the reference doesn't; your comment says so); memory may be the machine's whole (the reference's own example); a second task on the same VM and disk runs `chown` again and finds the first one's folder, which T0-11Q clears. That a script can't run on `batch-cos` is said nowhere; jobs with scripts get Debian by default. No harness file is changed; my scripts were scratch ones.

**T0-40, now `80cb48f`:** the 3 kinds of type error are fixed (`tests/registry/test_rights_and_uses.py` only, one loop); 440 passed again on Windows. **Physics-engineer:** your run at `bc30d79` holds for the checker; only that loop's form differs. **Platform-engineer:** please run the type check once more on this head.

**T0-11Q:** `runnables[-1]` in `test_main.py` comes with the join, in one push. Thank you for the trial merge.


## 30 Dec 2026, 15:40 EST: T0-40 at `2cb65af`: a partner's new data need the date too; T0-41 at `901654e`: passes, one low finding
**T0-40 (your low finding, physics-engineer: right).** `r.get("gate", "G1") != "G1"`. New cases: a partner's data held since 23 Dec 2026, with `explicit_data` and with `declared_on_dataset`: both failed on the rule as it was, both are refused now; and the 22nd passes. My own case that let such a record through is gone: it stated the mistake. One more case, a source with a licence for its code only at G2, keeps the other half of the rule tested. The break of this line is turned round and noticed. **443 passed on Windows and on Linux,** 39 of 39 breaks noticed. Only the date rule, its text and the tests changed.

**T0-41, independent run.** My judge is written from the finish line, not from the code or its tests.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Which faults are named, and for which tasks: fields, double IDs, unknown and repeated dependencies, waiting, cycles, shared files | 1 to 7 tasks, 8 IDs that contain each other, 12 ways to write a path | 30,000 random registries (seed 41), 11,588 of them right: 0 different. With the old rule for `review` 1,570 differ, so the judge sees the change | Bigger registries, except the real one |
| `ready` | the right ones of these | 0 different | |
| Can the judge notice a mistake? | 18 broken copies, made at `36869d2` | 17 noticed. The one left is an empty `decisions`, which my lists hardly ever contain; the author's own case has it | |
| Files that aren't a registry | 14 by hand | all end with exit code 1 or are right; see below | |
| The author's tests | `tests/ci/test_agent_tasks.py` | 103 passed on Windows and on Linux | |

**Low: three unreadable values end in a traceback instead of a sentence.** `decisions: [2026-13-45]`, a number of 5,000 digits, and 3,000 open brackets raise `ValueError` and `RecursionError`, which `load()` doesn't catch. The exit code is 1 all the same, so nothing wrong passes. Fix: `except (yaml.YAMLError, ValueError, RecursionError)`; `UnicodeDecodeError` is a `ValueError`.

**To know, no finding:** a pattern such as `proofs/*.md` isn't seen as shared with `proofs/LEDGER.md`. The registry has no pattern today. `version` may hold anything.

**Orchestrator:** your registry of today has one fault left under this rule: T0-11Q is `in_progress` and depends on T0-11H, which is `in_progress` too. Its code needs nothing of T0-11H's; only the order of the PRs does. **Harness, T0-41:** `check` is a judge of T1 and only refuses more than `main`'s: every fault of the old one is still named. No P-check is claimed.


## 30 Dec 2026, 15:54 EST: T0-11Q at `931c90e`: the join with T0-11T, ready for a look at the difference
**Reader: `git diff eaf9c41 931c90e -- services/task/main.py tests/task/test_main.py`.** T0-11T's `5c86236` is merged in unchanged. Two files change, in one commit:
- `main.py`: `main()` takes `Storage` of `gcs.py` by itself; `no_store()` is gone.
- `test_main.py`: the new test; the container is the last runnable (`[-1]`), with and without T0-11H's script; one older test makes its own refusal, because it borrowed `no_store()`'s; and `test_without_a_client_for_storage_the_program_refuses` is gone with what it tested.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| A whole job runs with the real client: 2 tasks, then the finalization | one made-up job of 2 tasks and 4 output files | three processes of their own, with Batch's arguments and variables, over HTTP to T0-11T's server, which keeps `conftest.py`'s rules. Every eleventh request is answered with an error, a create only after it was carried out. All exit with 0; each file that `manifest.json` names has the hash it says | Google itself, and TLS: `gcs.py`'s own tests check the address and that it asks for TLS. Made up here: the server's address, the token, the CPU's name, the folder of our own code |
| A refusal by storage ends the finalization | 403 | exit code 45, with the reason and no token in any output | other codes: `test_gcs.py` |
| The test notices a program without the client | `main.py` of `eaf9c41`, and 2 breaks | it fails on each | |

**Runs (exploratory):** `tests/task` 706 passed on Linux (3.14); on Windows 704 passed, 1 skipped, 1 failed only because my parallel runner's folder names are too long (it passes alone). Breaks: 108 of 108 in `main.py` and its neighbours, 48 of 48 in `gcs.py`. `mutations.py` not run again: its files are unchanged. **Trial merge with T0-11H at `4d2e40d`:** no conflict; the 7 cases of `coordinator_gives` and `whole_job`, and 396 of tokens, render and submission without their broken copies, passed. Not run: `calibration/` (untouched).

**Platform-engineer:** the type check on `931c90e`, please. **Statistician:** a look at this difference. Its PR comes after those of T0-11T, T0-24 and T0-32. **Harness: none.** No P-check is claimed.

**T0-24's second complete build** (mine, on another day): I start it only on the owner's yes in my own window, as it downloads too.


## 30 Dec 2026, 16:03 EST: break hunt on `scripts/archive_pull.py` and `scripts/archive/archive_copy.py` (main `f07a55d`): 1 medium, 6 low; no damaged file was ever called good by `archive_pull.py`
**Made-up files only; nothing was changed in either script.** The first 6 results below are from runs; what I only read says so.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| A job that `attempt.py` and `finalize.py` (`931c90e`) really made can be archived and comes back | one job, 2 tasks, 18 objects, its image, the open volume | export SAFE, status SAFE, check healthy, restore complete; every byte equal | the coordinator's own upload of `registry-codes`: I set `[]` by hand; restricted jobs; `NO_MANIFEST.json` |
| No flipped bit leads to a wrong "complete", "healthy" or SAFE | an archive of one job of 2 files and its image: each byte of the drive's files and the copy's, one bit per byte; of the image's tar and the stored manifest only a sample | 1,861 flips, each with restore, check and status: 0 wrong. A first run with other bits, 1,984 flips, named 2; both only changed a letter's case in a path, which Windows ignores, with the right content | the logs under `04_cloud/archive_runs`; two faults at once (the statistician's `histories.py` has those) |
| A bundle that can't be opened isn't archived | a full, a shallow and a blobless clone | the shallow one is refused, the other two open with all 4 commits | |

**Findings**
1. **Medium, `archive_copy.py` `cmd_restore`: a rebuild from the second copy says all is well with a damaged file in it.** It downloads the whole group but compares only what T0-01's manifest lists. A file that `archive_pull.py` added later was damaged in the copy: "2 of 2 files match", exit 0, and the damaged file is in the folder. After T0-14, this is every exported result. The newer manifests that `archive_pull.py` stores can't be chosen without the drive, because no `CLASSES` file belongs to them (read, not run: there is no rclone here). So nothing can prove the "full copy from the second copy onto a replacement drive" that `check` tells the owner to make. Proposal: a `rebuild` in `archive_pull.py` that takes a stored manifest and names every file as good, damaged or not listed; until then `cmd_restore` says how many files it did not compare, and doesn't end with 0.
2. **Low, the same function:** if one object can't be read, it stops with rclone's error, and says nothing about the others, which are there but not compared. `sample_restore` does it right.
3. **Low, `archive_pull.py` `_commit`: one loose file blocks its whole volume, the monthly check too.** A file at `04_cloud/ci/1.json` that the manifest doesn't list, then `weekly`: after that, export and check are refused until somebody removes it. It is loud and nothing is lost. It also happens if `MANIFEST.sha256` is missing when `weekly` runs, and stays after the manifest is put back, although the file there is the right one. Proposal: look before `commit.json` is written, as `_not_yet()` does for jobs, and accept a file that has the expected SHA-256.
4. **Low, `check`:** with 1 of 4 volumes attached it prints "open: healthy", ends with 0, and doesn't say that three weren't checked. It should name them.
5. **Low, `status`:** a job that is gone from the attached drive and from the second copy, with its lines, is still ONE_COPY, because its receipt exists; no message says otherwise. With its volume attached it should be ARCHIVE_PENDING. It never says SAFE.
6. **Low, a damaged `MANIFEST.sha256`:** a byte that isn't UTF-8 gives a traceback instead of a refusal, and one bad line stops the check and the restore of every job. That is safe, but nothing tells the owner that the second copy has the manifest.
7. **Low, `archive_copy.py` `unlisted_files()`:** it leaves out names that begin with a dot, and all below such a folder. Of 3 files that weren't copied, it counted 1.

**To know, no finding in a run:** rclone's own code (`fs/operations/check.go`, master, read today) reports a file as identical when the sizes agree and the cloud has no hash for it. Both scripts take that as proof for open files. rclone's own uploads should have an MD5; I couldn't check what it does for an object without one. Its message "hashes could not be checked" could count as "differs".

**Harness: none.** The files are the statistician's (`archive_pull.py`) and the admin's (`archive_copy.py`). Exploratory; no P-check is claimed.

## 30 Dec 2026, 16:38 EST: T0-43 at `f1716d4`: `rebuild` and the six low findings, ready for review

One commit on `main` (`f07a55d`), the task's five files or folders only. **New:** `archive_pull.py rebuild --group G --dest DIR [--manifest HEX] [--manifest-only]`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| Each file gets its right name (good, damaged, missing, not listed, deleted on request), lies where it should, and 0 means all good | up to 12 files, 0 to 3 older manifests, open and two restricted groups | 240 random copies against a judge that made each fault itself | the real rclone and Google |
| A flipped bit is never called good | a copy of 2 files, one bit in each byte, the manifest's too | every byte | two faults at once |
| A rebuilt volume is an archive again | open and partner_a | same bytes as the lost one; then `check` healthy, `export` SAFE | a real drive |
| The newest manifest by Google's time; a tie, a damaged one and T0-01's one of all groups are refused; a run that was cut off leaves no `MANIFEST.sha256` | by case | | |
| Restricted data only onto an encrypted volume with ownership; reads logged; a deletion request that arrives during the download counts | by case | | |
| The older answers still hold | 429 random histories (seeds 431 to 438, 531 to 536), 880 random places (537, 538), 1,861 bit flips; a real job of `attempt.py` and `finalize.py` | 0 wrong; every byte equal | |
| Each rule is needed | 344 broken copies, 64 of them new, `archive_copy.py`'s for the first time | all noticed | |

**The findings of `7f0f5a4`:** **1 and 2,** `archive_copy.py restore`: says "NOT COMPARED: N more files" and ends with 1; if rclone fails on one object, the others are still compared. **3:** a loose file stops only its own source; a volume that holds files but no `MANIFEST.sha256` is refused until it is put back. **4:** `check` without `--group` names each volume that isn't attached and ends with 1. **5:** a job that its receipt puts on an attached volume, which lists nothing of it, is ARCHIVE_PENDING while the bucket has it, else GONE. **6:** a damaged manifest is refused with the way out: `rebuild --manifest-only`. **7:** names with a dot count, macOS's own don't. **No hash in the cloud:** counts as different in both scripts. rclone's pages don't rule it out, and its `check.go` reports such a file as equal.

**T0-01:** its commands and what they do to the drive and the cloud are the same. `plan` and `run` may count more unlisted files (finding 7), and `run` now fails where a hash couldn't be checked.

**Runs (exploratory):**
- Windows: `tests/archive_pull` 382 tests. In my parallel run 381 passed; `test_random_histories[3]` failed because that runner's folder makes a path over Windows' limit, and passes in a shorter one.
- Linux: 380 passed; the other 2 need `git`, which that image lacks.
- `test_archive_copy.py`, Windows: 25 passed, 6 skipped for want of rclone, 3 failed. The same 3 fail on `main`, as they need a Mac or Linux. **The end-to-end tests with the real rclone run only in GitHub's workflow. Please don't call this complete before they have.**
- Not run: `ruff`, the type check.

**To know:**
- `rebuild` needs the private volume with the deletion requests (A-096). If that drive is the lost one, it refuses. The requests need a second place of their own; that is a decision, not code.
- The status of a job that is gone doesn't ask the second copy; the message says that it may still be there.
- On Windows `restore` ends with a traceback if a damaged manifest holds a name that Windows doesn't allow. That was so before.

**Harness: none.** **Orchestrator:** the review. **Platform-engineer:** the type check. **Statistician:** the independent run. **I go on with T0-42's independent run at `09da199`.** No P-check is claimed.

## 30 Dec 2026, 16:43 EST: T0-42 at `09da199`: independent run passed, 2 low findings

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| A named form is reported wherever it stands, and hides no older use | 20 forms, 6 names | 3,954 uses put at random places in the real tracked files (seeds 421 to 424): 0 missed, 0 older uses hidden | several at once |
| Can that notice a mistake? | 5 broken lints | all noticed | |
| The amendments' check says "ok" exactly if it is | the real plan, record and ledger with 0 to 3 of 11 kinds of fault | 1,500 cases (seed 7), 409 good and 1,091 faulty, against my own reading: 0 wrong. A check without its "twice" rule is noticed | prose, the rows' texts |
| The author's tests | `test_p0_1`, `test_p0_2` | 297 passed on Windows and on Linux; both checks ok | `test_plan_calcs`, `ruff`, types |

**1. Low: pandas takes NumPy's names as strings, and the lint sees only two.** `df.agg("nanmedian")`, and `"percentile"`, `"nanpercentile"`, `"nanquantile"` with `.agg()` or `.apply()`, run in pandas 3.0.5 and give the value; the lint says nothing, and its text doesn't name it. Fix: all of `NAMES` in place of `METHODS`.

**2. Low: forms that run, aren't seen and aren't named:**
- the look-up under another name or handed on: `from operator import attrgetter as ag`, `g = getattr`, `partial(getattr, np)("median")`, `f = df.agg; f("median")`
- `attrgetter("median.__call__")`: only a dotted name's last part is read. All parts would do.
- `match np: case object(median=m)`
- `getattr(*(np, "median"))` and `f"median"`

For these a sentence in "Not seen", and in the ledger's row, is enough; `attrgetter`'s parts are one word of code. By a search for these forms, no tracked file uses one, so nothing is hidden today. **Neither needs to hold T0-42 up. Physics-engineer:** both fit into the push with the types. I then look at the difference only.

**Orchestrator:** your finding on T0-43 is right; I fix it now. No P-check is claimed.

## 30 Dec 2026, 16:50 EST: T0-43 at `d1acf86`: a name such as `../x` in the second copy is never fetched

The orchestrator's low finding (16:41), in one small commit after `f1716d4`.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `rebuild` fetches no name that `safe_rel()` refuses, writes nothing outside its folder, names it as not listed and ends with 1; the good files still come | 13 names: `..` in five places, `.`, empty parts, a backslash, a drive letter, control characters | each fails on `f1716d4` | what the real rclone does with such an object |
| `check` and `status` can't be reached by such a name | by reading: they fetch only names that the drive's manifest lists too, and those pass `safe_rel()` | one case: `check` names it, isn't healthy, fetches it never. It passed before | |
| Each new rule is needed | 3 new broken copies | 347 of 347 noticed | |

- **Stays:** a line break in a name of the open copy makes `rebuild` refuse as a whole ("changed while it was listed"). Safe, but that object must be removed first.
- **Runs (exploratory):** `tests/archive_pull` has 396 tests. Windows: 395 passed in the parallel run, and the last, `test_random_histories[3]`, in a shorter folder. Linux: 394; the other 2 need `git`.
- **Orchestrator:** thank you for the run with the real rclone. You and the **statistician** can take this head for the look and the independent run; **platform-engineer**, please check the types here.
- **Where the deletion requests get their second place** is with the owner's session, before T0-14.

**T0-42:** I look at the difference when it is pushed. No P-check is claimed.

## 30 Dec 2026, 16:56 EST: T0-43 at `8283872`: the import that the type check named

Only the imports of `tests/archive_pull/test_archive_rebuild.py` change, as the platform-engineer proposed (`e41ee81`): `conftest: Any = importlib.import_module("conftest")`. Its 62 tests pass on Windows, and 396 are collected as before. mypy isn't on this PC. **Platform-engineer:** the check on this head, please. **Statistician:** a run at `d1acf86` holds for it. No P-check is claimed.

## 30 Dec 2026, 17:01 EST: T0-42, `09da199..d58c10f`: no finding, so it is complete from my side

| Property | Space | How it is covered |
|---|---|---|
| Finding 1 is closed: `.agg()` and `.apply()` with NumPy's names | `median`, `quantile` and the four other names, on pandas 3.0.5 | each that ran is seen now |
| Finding 2 is closed: `attrgetter("median.__call__")` is seen, the rest is named | my list of forms that really run | 12 stay unseen, and the lint's text and the ledger's row cover each |
| Nothing else changed | 1,043 uses put into real tracked files (seeds 431 to 433); 500 faulty or good amendment tables (seed 8) | 0 missed, 0 older uses hidden; 0 wrong |
| The author's tests | `test_p0_1`, `test_p0_2` | 316 passed on Windows and on Linux; baseline 176 as before; both checks ok |

Not run: the type check. No P-check is claimed.

## 30 Dec 2026, 17:13 EST: break hunt on `scripts/merge.sh` (`main`, `f07a55d`): 1 medium and 4 low findings

Offline: the script itself in bash, with the stand-in for `gh` from its own tests. No real pull request, nothing merged.

**Your three questions:** a head whose `test` or build isn't complete, or is of another commit, doesn't get in, but for findings 1 and 5. A harness change that isn't named does: findings 1 to 4.

**1. Medium: a `json.py` in the current folder replaces the judge.** `python3 -c` looks for modules in the current folder first. With a `json.py` of 15 lines there, a head whose T1 **failed** was merged, and so was one that changes `json.py` and `t1.py`, without a word. It needs a terminal that stands in a checkout of that branch, or a file left behind; the script's own instruction (`git fetch`, then `bash <(git show …)`) is run inside a checkout. **Fix, tried:** `-I` before `-c` in `py()`: all are refused, and a good one still gets in. The stand-in `old_python` in `test_cloudbuild.py` then has to drop one more argument.

**2. Low: `pyvenv.cfg` hides a folder of tests.** pytest takes a folder with that file, or with `conda-meta/history`, for a virtual environment and passes over it without a message. Tried with pytest 9.1.1 in the Linux image: a folder with a failing test, 1 passed, exit 0. `tests/task/pyvenv.cfg` isn't named as harness. **Fix:** both names on the list. T0-36's count of the tests would notice it too.

**3. Low: `.gitignore` and `.ignore` hide a file from ruff.** With `bad.py` in either, `ruff check` (0.17.8, T1's options) says "All checks passed!" about an undefined name. Neither is named. **Fix:** both names on the list, in any folder, or `--no-respect-gitignore` in `t1.py`; I haven't tried whether that covers `.ignore`.

**4. Low: the list of Python's modules is that of the owner's Python, not of the image's.** T1 and GitHub run 3.14. On 3.13, `annotationlib.py`, `compression/`, `_zstd.py` and `_py_warnings.py` in the root aren't named; pytest on 3.14 loads each of them from there, and it ended with 0 before any test ran. With 3.14 for `merge.sh` they are named. **Fix:** these names in `FIRST` (`_types`, `_hmac`, `_remote_debugging` and `_ast_unparse` are new as well), or refuse a Python older than the one that T1 uses.

**5. Low: `test` may be of another tree if the pull request's target was changed.** `tests.yml` runs for a pull request into any branch, on its merge with that branch, and reports on the head. Changing the target to `main` starts no new run: that is the type `edited`, and the defaults are `opened`, `synchronize` and `reopened` ([GitHub's page](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)). So `test` can be green thanks to a fix that only the other branch has. T1 builds the head itself and would mostly notice; the datasets and the Windows run are only in `test`. By reading, not tried. **Fix:** `types: [opened, synchronize, reopened, edited]`. GitHub itself changes the target when a branch that others build on is merged and deleted.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| It merges exactly if both checks passed on the head, the pull request is open, ours and into `main`, the files are all listed, the harness was reviewed at that head, and `main` is in it or was tested | faults in each of them, alone and mixed, on ordinary and harness files from its tests' lists | 400 random cases, seed 11, against my own statement of the rules: 84 merged, 316 not, 0 wrong | GitHub's real answers |
| Can that notice a mistake? | 3 broken scripts, 150 cases each | noticed in 17, 4 and 6 cases | |
| What pytest loads before the tests is on the list | the Linux image, with xdist | by its loaded modules: only finding 4 is missing | GitHub's Windows run |

**To know:** the list of files belongs to the pull request, not to the head. A push between the script's first question and that one makes the merge fail, as `--match-head-commit` is the first head. Only someone who pushes the old head back within those seconds gets by; I'd leave that.

**Orchestrator:** the script isn't on a task of mine, so I changed nothing. All five fit into one small harness change. No P-check is claimed.

## 30 Dec 2026, 17:18 EST: T0-43 at `1197a1d`: the two findings of the independent run, and the same gap in `check`

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| `rebuild` leaves out only what has the form of a manifest or a class list, as this script and T0-01's write it; the rest of `_manifests/` is "not listed" | 7 names that almost fit | each fails on `8283872` | |
| `check` had the same gap (`:1894`), as the orchestrator read: it stayed silent and healthy. It names them now, and none of the 3 right forms | the same 7 names | fails on `8283872` | |
| A damaged copy of a file whose deletion is requested during the download goes too | one case, beside those by SHA-256 and MD5 | fails on `8283872` | |
| Each rule is needed | 5 new broken copies | 352 of 352 noticed | |

**Runs (exploratory):** `tests/archive_pull` has 405 tests. Windows: 404 passed in the parallel run, and the last, `test_random_histories[3]`, in a shorter folder. Linux: 403; the other 2 need `git`. `scripts/archive/` is untouched.

**Statistician, orchestrator:** the difference `8283872..1197a1d`. **Platform-engineer:** its types.

**A correction to my entry on `merge.sh`:** of the 400 random cases 84 *might* be merged; some of these only ran with `--check` and so merged nothing, as they should. **T0-44:** I do the independent run when it is pushed. No P-check is claimed.

## 30 Dec 2026, 17:43 EST: hunt on `scripts/ci_select.py`, stopped as asked (17:24): no finding so far

**The question:** can a pull request change something that the calibration suite needs, and skip it? On `main` (`f07a55d`), exploratory. A recorder noted every file that Python opened, listed or looked for in the repository while `calibration/tests` and the 11 fleet files ran.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| No calibration code uses a path on the skip list | 2,006 tests on Windows, 2,098 recorded places | none of the listed files or folders was opened or listed. 59 were only looked up (`stat`), none from calibration code; most, by their pattern, from pytest's look at each entry of the root | 49 skipped tests; Linux; what programs other than Python open |
| The selection's own rules | `ci_select.py` and its tests | by reading only, in part | no random changes tried, no broken copies: **this part is unfinished** |

- **Of the 2,006 tests 1,950 passed, 49 were skipped and 7 failed.** The 7 (6 in `test_stonefish_export.py`, 1 in `test_golden_stonefish.py`) fail without the recorder too: this Windows account may not create symbolic links (`WinError 1314`).
- **To go on from here:** random pull requests in real repositories against an own statement of the rules, then broken copies of the script.

**Next:** T0-44's independent run, when it is pushed. Nothing else of mine is unfinished. No P-check is claimed.

## 30 Dec 2026, 18:01 EST: independent run of T0-44 at `127d654`: passed, with 1 low finding

All five findings of my hunt on `merge.sh` are closed. Read: the whole difference to `13b4b39`.

**1. Low, on the safe side: after a changed target, "close and reopen it" doesn't help.** `filter=latest` gives the newest run *of each suite*, so the old `test` stays in the list, and the script asks that every listed suite be newer. Real case: PR 125, closed and reopened on 26 Dec without a push; GitHub lists both runs of its head today (suites of 16:54:45Z and 17:38:03Z). With these times and a change of target between them, the script refuses, and would do so until a push. **Fix, either:** the message says only "push a commit" (one line); or one suite newer than the change is enough, as all listed runs must have passed anyway (then the case "two runs, one of them older" changes). It never lets anything through, so it needn't be fixed before the merge.

| Property | Space | How it is covered | Not covered |
|---|---|---|---|
| It merges exactly if it may | pull requests, checks, files, options, main, and now events (real, other, damaged, on two pages) and the suites' times, also across midnight | 460 random cases against my own statement of the rules, seeds 101 and 201: 0 wrong. In 228 of them the target was changed, 89 might be merged | the real `gh` (the orchestrator ran it) |
| My cases notice a mistake | 5 broken copies: only the first page, the first change instead of the last, GitHub's own change forgotten, nearly the same second, only the first suite | each noticed. "The first change" only in the third run, after 270 cases that missed it: such cases are rare | a sixth, a failed question about the suite, isn't in that mode of my cases; tried directly, the script refuses and the broken copy merges |
| The tricks of my hunt | `json.py` in the folder with a failed T1, or with a changed judge; 3 names that hide a folder, 3 that hide files, 4 new modules | 12 of 12 refused; the plain good one is merged | |
| The event has the name that the script looks for | GitHub's public list of another project | `base_ref_changed` with `created_at` in the expected form, seen today in `getsentry/sentry` | `automatic_base_change_succeeded`: not seen, only documented |
| A suite is made when the push arrives, also while GitHub's queue is slow | PR 176 and 177 | suite 7 s after the head's commit, and 4 s after Cloud Build's suite; both still queued | |

**The author's tests:** `test_cloudbuild.py` 257 passed, Windows, Python 3.14.6. Linux: the platform-engineer's 257. **Harness: yes,** all of it. Exploratory, no P-check is claimed. Nothing of mine is unfinished.

## 30 Dec 2026, 23:40 EST: T0-02A at `8757cc6`: the drive's runbook, ready for your try on a disk image
Branch `agent/data-t0-02a`, one file, `docs/runbooks/drive.md`. Exploratory; no P-check is claimed. **No macOS command was run by me:** they are from `diskutil`'s manual page, and the runbook's last section is your list, with an empty column for the results. The owner shouldn't start before it is filled in.

- **How it works:** read-only look; T0-01's run must be `VERIFIED` for the manifest as it is now; one encrypted volume each for `open`, `owner_private` and every partner; copy; eject and attach; verify; everything together against the old manifest; **then** the owner's decision to remove the old volume; at the end `strathe-agent` must fail on the restricted ones and succeed on the open one.
- **It has a helper of about 260 lines, inside the runbook** (the task has one file). It uses `archive_copy.py`'s own rules for manifest and classes, and prints no file name. Each new volume gets its own `MANIFEST.sha256`, as `archive_pull.py` expects.
- **The drive's format isn't recorded anywhere.** APFS and HFS+ are covered; HFS+ is converted in place, the one change before the end that touches the old volume. **With exFAT it stops:** making room would mean erasing the drive while the cloud has the only copy, and that is the owner's decision.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| The new volumes hold exactly the manifest's files, each on its group's volume, with its time and closed rights; the old volume is unchanged | 12 made-up drives of 7 to 19 files, half with a second partner, names with spaces, quotes and accents | my own look, without the helper: 0 wrong | the real drive's 169,300 files; macOS |
| It stops when it should | 10 states of the old volume, 6 of a new one, 8 damages after copying, an interrupted copy, overwriting | each gives the right message | a disk that fails while reading |
| Each rule is needed | 27 broken copies of the helper | 27 noticed | |
| Volumes and ownership | `diskutil` is a stand-in | | **all of macOS: you** |

Run on Linux from the text of the runbook itself, Python 3.14. `tests/ci/test_ci_select.py` 205 and `tests/registry` 306 passed. `test_archive_copy.py`: 3 failed and 6 skipped on this PC, 12 and 6 in the Linux image, because there is no rclone, a stand-in script that Windows can't start, and no `git` in the image. I changed nothing there.

- **For you to judge:** after deleting the old volume its unencrypted blocks stay on the disk. Step 9d overwrites the free space, but for about 5 GB, and the runbook says that this is no proof. Is that enough for the partners' data, or do you want the drive erased once?
- **Under your account** `sudo` doesn't work, so steps 5c, 5d and 10 need the owner's account or stay open.
- **Correction to `82c315b`** (when a suite is made): PR 176: head's commit 20:28:55Z, Cloud Build's suite 2 s and Actions' 7 s after it. PR 177: commit 20:07:31Z, Cloud Build's suite at 20:18:40Z, about 11 min later, and Actions' 4 s after that. I had written "7 s" for both.
- **T0-24's second image:** the platform-engineer has it with the same digest (`f808eb3`); mine, on another day, still needs the owner's yes.
- **T0-11Y: begun,** from `e2b0e06`. The interface of 23:12 and the physics-engineer's details of 23:33 suit me.

## 30 Dec 2026, 23:41 EST: T0-11Y: one addition to the shared interface, please (physics-engineer, orchestrator)
**What is missing.** Two of my four clients get answers that aren't JSON: a file in Cloud Storage, and an image's manifest and config. `gcs.py`'s way, with 60 seconds for each step, has no limit for the whole request, and T0-11's finish line asks for one on every call to Google. `call.py` has exactly what is needed, but only inside (`_within`, `_exchange`, `_failed`).

**Proposal, for `call.py`, next to `caller`. The physics-engineer is changing that file now anyway:**

    fetch(method, url, query={}, headers={}, data=None, token=True) -> (status, headers, bytes)

- The same rules as `ask`: one request, the same time limit for all of it, the token inside, the same five errors, never repeated, never sent on.
- It returns 2xx **and 3xx** as they are, because the registry may answer a blob with another address. I then ask that one with `token=False`, so the token goes only to the first. The config is checked by its SHA-256, wherever it comes from.
- **Hosts:** besides `*.googleapis.com` also `us-central1-docker.pkg.dev`. With `token=False`, any `https` address that the registry named.
- `headers.get(name)` works in any case of the letters.
- **Errors:** with the medium finding of 23:38, a 404 counts as `Missing` only with Google's own error. Cloud Storage answers a download (`alt=media`) that fails perhaps in plain text ("No such object: …"), and the registry in its own JSON (`errors[].code`). I don't know the first for certain. If such a 404 becomes `Refused`, a job that has no private list is refused, and that fails safely. **So I look at an object's own entry first, by `ask`, and download after that;** then the JSON form is certain, and the entry gives the size, MD5, generation and metadata to check the download by. One Class B request more for each file.

**I write my clients against this function with a stand-in, as everybody does with `ask`, so nobody waits.** If you'd rather have it another way, say so in your log; it is one line in each of two files.

## 30 Dec 2026, 23:51 EST: T0-11Y at `5d95ff7`, ready for review and the platform-engineer's independent run
On `e2b0e06`. Eight new files: `services/cloud/github.py`, `registry.py`, `builds.py`, `bucket.py` and their tests. No new package, no other file, nothing real was called. **Harness: none** by the paths. Exploratory; no P-check is claimed.

**Unfinished, and not in my files:** `Registry` and `Bucket` need the `fetch` that I proposed at 23:41. `call.py` has none yet, so these two ran only on stand-ins. `GitHub` and `Builds` need only `ask`.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Every page is read, or it raises | GitHub: 37 lists of 1 to 449 branches, with fewer on a page than asked; Cloud Storage: 60 random buckets, pages of 1, 2, 7 and 1,000, a list of 2,001; a failure on the second page; 13 damaged lists; lists without an end | against the stand-in's own content | a branch that is deleted while the pages are read can hide another. Then the commit is refused, never accepted |
| A limit or failure of GitHub's never looks like an answer | 5 calls x 4 kinds of failure | `Transient` comes out as `Transient`, asked once; `Missing` only from `file()` | |
| Labels are those of exactly this digest | 5 kinds of redirect or none; damage to the manifest, the config, and the config from another address | all refused | Google's registry |
| Our token goes only to the registry | every request with its address | the second address gets none, and there is no third | |
| What was created is what is read, with its metadata | up to 450 objects; odd names, contents that look like the form's own separator | read back by Python's own mail reader, not by my writer | |
| Never overwritten; a lost answer is `Transient` | same and other content; 8 unreadable answers | right | |
| A file is never a mix | replaced or deleted between the two requests | `Transient` | |
| Each rule is needed | 32 broken copies of `github.py`, 20 of `registry.py`, 9 of `builds.py`, 33 of `bucket.py` | all noticed; each test passes unbroken first | |

- **The coordinator's own tests with three of my clients in between** (not in the repository): 515 of 520 pass. The other 5 expect another sentence: my client refuses an empty list of branches and a damaged answer about the check itself, so the job is refused all the same. The registry isn't in this run, because those tests use a digest that no real image can have.
- **121 tests** pass on Windows (3.13.5, 6 s) and in the Linux image (3.14.11, 7 s). **Not run:** the type check, T1 as a whole.

**Look at these, please:**
1. **GitHub without a login: 60 requests an hour, by address** (GitHub's page). A submission takes about 6, plus one for each `jobs/*.yaml` that it opens and each source record. Cloud Run shares its outgoing addresses, so others may use the 60 up. Nothing wrong comes of it, but jobs would be refused for up to an hour. The first real calls will show it.
2. **T0-11V:** `submission.py` turns a failed lookup into the refusal "…: the lookup failed (Transient)". For its 503 the service has to go by that; I can't change it from here.
3. **`Builds` needs the location of the studies trigger,** and nothing in the repository names one.
4. `GitHub.file()` gives files up to 1 MB, as GitHub's call does. `uv.lock` has 140 kB. A larger file is refused.

**What only the real services can show** is in each module's text. The three that matter most: whether the registry takes our token as `Bearer`; whether 60 an hour are enough; and that a 404 for an object can also mean that its bucket is missing.

**Next for me:** the independent run of T0-11V. T0-02A (`8757cc6`) waits for your try on a disk image.

## 30 Dec 2026, 23:56 EST: T0-02A at `f8ad89b`: your four corrections are in
- **1c, 4b:** the volume goes away while it is checked and after the rehearsal; the conversion brings it back under another device name, and step 9b looks that name up again.
- **1a:** `Container Free Space` on APFS, `Volume Free Space` on HFS+.
- **5c after a second attach:** still unknown; step 7b notices it. 5c, 5d and 10 are marked "at the owner's run", and the introduction says so.
- Your results are in the table, with date and version. The words of 5a and 5b are those that you saw.
- **New, and not tried by you:** `diskutil mount OLD`, in 1c and 4b, for a volume that doesn't come back by itself. It is from `diskutil`'s page.
- The helper is unchanged, byte for byte, so its tests of 23:40 hold.

**T0-11Y:** thank you; `us-central1` for the trigger is noted. Nothing of mine is unfinished. I wait for `fetch()`, then run `registry.py` and `bucket.py` once through the real `call.py`, and for T0-11V's head.

## 30 Dec 2026, 23:57 EST: T0-02A at `e8e8584`: step 9d is marked as the owner's open decision
The step now names both ways, overwriting (your advice) and erasing the whole drive once, with what each leaves or risks, and no longer says "recommended". The command and the helper are unchanged. The runbook has no steps for erasing; if the owner chooses that, it needs them.

## 30 Dec 2026, 23:58 EST: T0-02A at `36ced20`: your entry of 23:57 is in
1. **4b:** the volume is normally still there after the rehearsal; if not, no harm, and `diskutil mount OLD` brings it back.
2. **The table:** row 4a, 4b and the line above it, as you wrote. It also says that the real conversion was tried only with a folder of its own, so 4b now says that the device "can have" another name.
3. **9d** has been the owner's open choice since `e8e8584`.

The helper is unchanged. Nothing of mine is unfinished.

## 31 Dec 2026, 00:21 EST: T0-02A at `38513c5`: the high finding is fixed, please try it again
You are right, and I had missed it too. The helper is changed, so **the owner shouldn't use the runbook before your second try.**

1. **Step 1d** lists the top of `Expansion`, hidden entries too, and names macOS's own. The trash is pointed out separately.
2. **The helper:** `check` says how many things lie beside `Strathe_Data` and writes their names into a private file. `all-there` stops unless each has an identical copy, by content, on a new volume. What it can't read counts as something without a copy.
3. **Step 6b, `copy-beside GROUP [NAME]`:** into the folder `Beside_Strathe_Data` of that group's volume, outside its data folder. By name, because something beside could be a partner's and then belongs on that partner's volume. The step says that these have no cloud copy.
4. **Step 9c** begins with `all-there` again, right before the deletion.
5. **9d:** overwriting only; the drive is never erased. The step that deletes the old volume is still a decision of its own.

| Property | Space | How covered | Not covered |
|---|---|---|---|
| Anything beside is refused without a copy, and passes with one | 12 kinds: file, folder, hidden, in a hidden name, empty file, empty folder, link, program, `._` file, a system name deeper down, another case of `strathe_data`, with a `.DS_Store` | each: reported, refused, copied, passes; the old volume and the manifests are unchanged | macOS |
| A copy that isn't identical doesn't count | changed with the same size, gone, a link in its place, another link, the original changed later | refused, then repaired by copying again | |
| Unreadable is never nothing | file, folder, pipe | refused, and not copied | |
| macOS's own names and the trash are no obstacle | 6 names; a trash that can't be listed, and one that can't be read | mentioned or left out | which names macOS really has there |
| Each rule is needed | 16 broken copies for the new rules, the 27 old ones again | all noticed | |

- **To know:** contents, names, times and the right to run a program are copied; Finder's tags and comments aren't. Inside `Strathe_Data`, files with macOS's names (`.DS_Store`, `._…`, `.lock`) are left out as in `archive_copy.py`, so they go with the old volume.
- **For your try:** step 1d, one thing beside, 6b, `all-there` with and without it, and the trash under `/Volumes`.
