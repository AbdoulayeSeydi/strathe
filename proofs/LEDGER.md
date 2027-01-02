# Proof ledger

The record of Strathe's claims and what supports each one (`REMEDIATION_PLAN.md` section 0). A claim is done only when its
check has passed on its authoritative platform and is recorded here.

## Documents

SHA-256 of the committed file, with LF line ends (what `git show HEAD:<file> | sha256sum` prints).

| Document | Version | Size (bytes) | SHA-256 | Where it is |
|---|---|---|---|---|
| `REMEDIATION_PLAN.md` | v8.20 (A-001 to A-106) | 445,142 | `63b877e11938fbc1ba241427cd08711f87e175085b30969c7dee5e182ec6a4e1` | This repository |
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

**Only P-0.8 is `PASSING` yet,** and only for the commit that it names.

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

### P-0.8 One commit gives one image
- **Claim:** two uncached Cloud Build runs of commit `ac16e18b6aedc99ca8f9aafb30ea9a44e0904c0c`, on different days, gave the same image,
  `sha256:6c469e96978290e417be1e0cea53bc3815f8cf4b84efd5b80bd83ad93a6f118f`, and its configuration contains no build-time value.
- **Kind:** tested property
- **Independence:** code: the digests come from Cloud Build's records and from the registry, and a separate program compares them;
  derivation: independent, because equal digests don't depend on how the image was made
- **Evidence:** builds `9dcff916-e94a-4f0f-af67-039cf1aed0a5` (28 Dec 2026, 01:49 UTC) and `887e559e-3209-4a85-bc09-ab865a0d992c`
  (29 Dec 2026, 19:58 UTC), by Cloud Build's and the registry's lists of 29 Dec 2026, 21:34 UTC. The checker's answer on `main`
  (`0d1740e`): `pass`.
- **Assumptions and scope:**
  - This commit, with its `uv.lock` (SHA-256 `0c6fb60009023ac59e565f702fa977f25c2d0fadcd8e984bb9c1e2281604e990`). T0-24 changes
    `uv.lock`, so the check is repeated after its merge, before an image built with it is used for a result that counts.
  - Builds on Cloud Build only. No build on another machine has been compared for this commit.
  - "No build-time value": equal digests exclude all that differs between the two builds. The configuration (environment, labels,
    history) was also searched for each build's ID, day, trigger and account, and for the project: none is there. Its times are the
    commit's and those of the pinned base image. A value that is the same in both builds and lies in a file of a layer wouldn't be noticed.
  - A build that is missing from Cloud Build's list and whose image never reached the registry would stay unseen.
- **Artifact:** `tests/proofs/image_builds.py`, tested by `tests/proofs/test_image_builds.py`
- **Re-check:** `python tests/proofs/image_builds.py COMMIT RECORDS LIST.json REGISTRY.json`, on new exports (its first lines say which)
- **Tier:** T1 · **Last passed:** 30 Dec 2026, by `results/ci/ac16e18b6aedc99ca8f9aafb30ea9a44e0904c0c/<build>/build.json` in
  `gs://strathe-results` · **Status:** `PASSING`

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
