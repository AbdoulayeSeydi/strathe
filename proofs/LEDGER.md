# Proof ledger

The record of Strathe's claims and what supports each one (`REMEDIATION_PLAN.md` section 0). A claim is done only when its
check has passed on its authoritative platform and is recorded here.

## Documents

SHA-256 of the committed file, with LF line ends (what `git show HEAD:<file> | sha256sum` prints).

| Document | Version | Size (bytes) | SHA-256 | Where it is |
|---|---|---|---|---|
| `REMEDIATION_PLAN.md` | v8.21 (A-001 to A-107) | 448,711 | `9576e19afce3a8f44511c8e548c39f08e3b9c241ce083563cc65848eb30b31fc` | This repository |
| `STRATHE_EXTREME_AUDIT.md` | The audit the plan is based on | 169,571 | `784ba2ad4beb07254a14bb1962c646e33681c20ca1ccba69813def15faf95a3d` | Held by the owner, and deliberately not in this repository. The size and hash are as the owner gave them, not recomputed here |

## What the T1 builds have cost (A-097, A-104)

Every build of `strathe-t1`, with the figures from its `build.json`, as the owner's session gives them. The limit is the $25 for shared
overhead (plan decision #17, A-104). **At $20 no further build is started, and the owner's session is told.** `build.json` says what its figure
leaves out, so the real cost is a little higher.

| Date | Commit | Build ID | Minutes | Cost (USD) | Total so far (USD) |
|---|---|---|---|---|---|
| | *No build yet* | | | | 0.00 |

## How to read an entry

- **Kind** (plan section 0): theorem, tested property, numerical diagnostic, statistical result, or physical validation.
- **Independence.** *Code:* is the reference separate code, an external tool, or the same code path (`shared`)? *Derivation:* was
  the reference worked out independently of the assumptions under test?
- **Tier** (plan section 2a): T1, T2 or T3.
- **Last passed** is the date and manifest of a pass in Google Cloud. Local runs are never cited (plan rule 9).
- **Status:** `PENDING` has no authoritative pass yet, `PASSING`, `FAILING`, or `EVIDENCE_WITHDRAWN`. Only `PASSING` entries may be
  cited in the README.

**Nothing here is `PASSING` yet:** Cloud Build's `strathe-t1` doesn't exist until Phase 0 step 7 (T0-08).

## Claims

### P-0.1 The plan is complete and unchanged
- **Claim:** the plan has every part its document manifest promises (sections 0 to 3 with 2a to 2e, Phases 0 to 7, sections 10 to
  16, Appendix A, the notation block, and IC-1 to IC-10), its size and SHA-256 are the ones above, and `PLAN_AMENDMENTS.md` has each
  amendment once, with no gaps and in the plan's own words.
- **Kind:** tested property
- **Independence:** code `shared` (one checker, tested on damaged copies of the plan); derivation: the list of parts is the plan's own
- **Assumptions and scope:** presence and identity of the text, not whether it is right
- **Artifact:** `proofs/plan_manifest.py`
- **Re-check:** `python -m pytest proofs/test_p0_1.py`
- **Tier:** T1 · **Last passed:** none · **Status:** `PENDING`

### P-0.2 One quantile convention
- **Claim:** for any number n ≥ 1 of finite real values, `nearest_rank(values, q)` returns the ⌈q·n⌉-th smallest, and the smallest at
  q = 0. The level q is an int or `Fraction` in [0, 1], used as given, or a float within 10⁻¹² of a multiple of 0.001 in [0, 1],
  taken as that multiple (A-092). It refuses empty input, any other level, NaN, ±∞, booleans and strings (A-040). No banned
  quantile or median use that `stats_lint.py` can see is added to the statistical code beyond `lint_baseline.txt` (A-087).
- **Kind:** tested property
- **Independence:** code: hand-computed cases, integer arithmetic for all 1,001 levels, and NumPy's `inverted_cdf` as an external
  reference; derivation: independent
- **Why it holds for every n:** all 1,001 levels, written as `p / 1000` and as `1 - (1000 - p) / 1000`, are tested to become exactly
  p/1000. From there the rank and the order use only integers and fractions, which don't round, so n doesn't matter.
- **Assumptions and scope:**
  - A float level just outside [0, 1], by up to 10⁻¹², is taken as 0 or 1, not refused. Other float levels, such as 1/3 or 0.0505, are
    refused: they need a `Fraction`.
  - Values are compared by their exact value. A real type that is neither a rational nor has `as_integer_ratio` is compared by its
    64-bit float value.
  - `np.longdouble` is wider than 64 bits only on some platforms, such as x86 Linux. Windows can only test a stand-in, so the real type
    is still to be tested in the Linux run.
  - The lint covers the files in `stats_scope.txt`. It can't see a name built or stored at run time (`getattr(np, name)`,
    `df.agg(how)`), `eval`, `exec` or `df.eval`, other look-ups by string (`vars(np).get("median")`, `globals()["median"]`), a
    look-up that it knows under another name or handed on (`g = getattr`, `f = df.agg`), a name in an f-string or after a star
    (`f"median"`, `getattr(*(np, "median"))`), a class pattern (`case object(median=m)`), a
    function's name as a string for a method that isn't on its list (xarray's `x.reduce("median")`), a banned function that another
    file hands on under another name or by a star import, functions that compute quantiles under another name (`df.describe()`,
    `statistics.median_low`, `scipy.stats.iqr`), a median written by hand, or notebooks.
  - The calls in the baseline still use other conventions. They are replaced after `CLEAN_REFERENCE`.
- **Artifact:** `proofs/nearest_rank.py`, `proofs/stats_lint.py`, `stats_scope.txt`, `lint_baseline.txt`
- **Re-check:** `python -m pytest proofs/test_p0_2.py`, `python proofs/stats_lint.py`
- **Tier:** T1 · **Last passed:** none · **Status:** `PENDING`

### CALC-1 The plan's own numbers
- **Claim:** the script in Appendix A prints, line for line and in order, the output in `expected_output.txt`, which has every figure
  that Appendix A's own "# expected" comments give.
- **Kind:** numerical diagnostic
- **Independence:** code `shared` (the script is the source of the numbers); derivation: shared
- **Assumptions and scope:** the numbers are reproduced, not independently derived. Simulated figures depend on seed 1 and on
  NumPy's random generator. Dollar figures use illustrative prices. Two rounding-noise figures (below 1e-12, which the script
  asserts) and the way NumPy numbers are written aren't compared.
- **Artifact:** `proofs/plan_calcs/coverage_power.py`, the same text as Appendix A; `proofs/plan_calcs/expected_output.txt`
- **Re-check:** `python -m pytest proofs/test_plan_calcs.py`
- **Tier:** T1 · **Last passed:** none · **Status:** `PENDING`

### PRE-1 A payload-loaded vehicle is the same vehicle plus its payload
- **Claim:** the mass matrix, Coriolis, force and righting-moment terms that `payload.py` writes about the loaded centre of
  gravity equal the original vehicle's plus the payload's; the Coriolis force does no work; drag at a point only removes energy.
- **Kind:** theorem
- **Independence:** code: symbolic (SymPy), separate from `payload.py`; derivation: shared rigid-body equations
- **Assumptions and scope:** the equations only, not that `payload.py` implements them
- **Artifact:** `calibration/stress/prove_payload.py`, written before the plan
- **Re-check:** `cd calibration && python stress/prove_payload.py` (it stops with an error if a term isn't zero)
- **Tier:** T1 · **Last passed:** none · **Status:** `PENDING`

### PRE-2 The tether model keeps its bounds
- **Claim:** over 400 random vehicles, cables and conditions, the cable model stays finite, never pushes, stays within its reach,
  adds no energy, comes to rest in balance, and changes little when the sub-step is halved.
- **Kind:** tested property (`calibration/TETHER_MATH.md` has the written proofs)
- **Independence:** code `shared`; derivation: the bounds come from the written proofs, which use the same model
- **Assumptions and scope:** the vehicle and cable ranges the script draws from, seed 0
- **Artifact:** `calibration/stress/prove_tether.py`, written before the plan
- **Re-check:** `cd calibration && python stress/prove_tether.py`. **It prints counts and doesn't fail by itself,** so a person or
  a wrapper has to judge them. It needs acceptance limits before it can be `PASSING`.
- **Note (26 Dec 2026):** the claim isn't supported as worded and needs investigation before anyone relies on it. The parts in
  doubt are "adds no energy", "changes little when the sub-step is halved" and the accuracy of the cable solver. This note
  records an open question, not evidence: exploratory local runs aren't cited here (rule 9).
- **Tier:** T2 · **Last passed:** none · **Status:** `PENDING`
