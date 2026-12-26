# Proof ledger

The record of Strathe's claims and what supports each one (`REMEDIATION_PLAN.md` section 0). A claim is done only when its
check has passed on its authoritative platform and is recorded here.

## Documents

SHA-256 of the committed file, with LF line ends (what `git show HEAD:<file> | sha256sum` prints).

| Document | Version | Size (bytes) | SHA-256 | Where it is |
|---|---|---|---|---|
| `REMEDIATION_PLAN.md` | v8.7 (A-001 to A-090) | 366,700 | `efcef20219bbd23e52acc5a345f3c69b82fd75d22a56d9fe1a64499533de7e2d` | This repository |
| `STRATHE_EXTREME_AUDIT.md` | The audit the plan is based on | 169,571 | `784ba2ad4beb07254a14bb1962c646e33681c20ca1ccba69813def15faf95a3d` | Held by the owner, and deliberately not in this repository. The size and hash are as the owner gave them, not recomputed here |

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
  amendment once with no gaps.
- **Kind:** tested property
- **Independence:** code `shared` (one checker, tested on damaged copies of the plan); derivation: the list of parts is the plan's own
- **Assumptions and scope:** presence and identity of the text, not whether it is right
- **Artifact:** `proofs/plan_manifest.py`
- **Re-check:** `python -m pytest proofs/test_p0_1.py`
- **Tier:** T1 · **Last passed:** none · **Status:** `PENDING`

### P-0.2 One quantile convention
- **Claim:** for the levels 0.05, 0.50, 0.90, 0.95 and 0.99, written as such, and 1 to 5,000 values, `nearest_rank(values, q)` returns
  the ⌈q·n⌉-th smallest value. It refuses empty input, a level outside [0, 1], NaN, ±∞, booleans and strings (A-040). No banned
  quantile or median use that `stats_lint.py` can see is added to the statistical code beyond `lint_baseline.txt` (A-087).
- **Kind:** tested property
- **Independence:** code: hand-computed cases, integer arithmetic, and NumPy's `inverted_cdf` as an external reference;
  derivation: independent
- **Assumptions and scope:**
  - **Outside those levels the rank can be wrong without a warning, which the review rejects (PR 123, finding 1).** Float rounding can give
    one rank too high when q·n should be a whole number: at 0.07 or 0.55, or at a computed level such as `1 - 0.95`. The function
    doesn't refuse them. `fractions.Fraction` levels are exact. An int too large for a float raises OverflowError. The code is
    the plan's own, so a fix waits for the owner's amendment.
  - The lint covers the files in `stats_scope.txt`. It can't see a name built or stored at run time (`getattr(np, name)`,
    `df.agg(how)`), `eval`, `exec` or `df.eval`, other look-ups by string (`vars(np).get("median")`, `globals()["median"]`), a banned
    function that another file hands on, functions that compute quantiles under another name (`df.describe()`,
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
