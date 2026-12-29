# Plan amendments

The numbered amendments to `REMEDIATION_PLAN.md` (its section 16). The plan changes only by a
numbered amendment. A-001 to A-103 are taken from the plan's section 15, which has the full reasoning. A-091 and A-092 reached the
plan first (PR 127) and were recorded here after it. A-093 to A-095 were written in the plan first (PRs 131 and 134) and reach `main` together
with their entries here (T0-19). From A-096 on, the entry here comes first.

**Rules (section 16).** Each entry records what changes and why, the evidence that prompted it, the ledger claims and
preregistrations it affects, and the date. An amendment may never relax a frozen tolerance, threshold, scope rule or
preregistered analysis after the data it governs have been seen. After an amendment, update the plan's SHA-256 in
`proofs/LEDGER.md` and run `python proofs/plan_manifest.py`.

**Reading the tables.**
- **Prompted by** is the review item or owner decision, and is also the reason for the change.
- **Claims** lists the P-checks that the plan's own entry names. It isn't a full impact analysis; "none named" means only that.
- **Preregistrations affected:** none for A-001 to A-103, because no preregistration existed yet.
- **Dates:** the plan doesn't date A-001 to A-083 one by one. They were in the plan when v8.4 was first committed, on 22 Dec 2026.
- **Reused numbers:** drafts committed on 22 Dec 2026 and withdrawn the same day (667a41c, 9cb4c59) used A-086 to A-093 for other
  changes. Those drafts were never adopted. The entries below are the only valid A-086 to A-093.

## v5 → v6 (fifth review): amendments A-001 to A-014

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-001 | V5-01 (P0) | Split conformal over three session roles with one frozen score function; exact statement of what is covered; CV+ alternative only with its proven 1 − 2α guarantee; P-5.4 | 5e, 2a, Phase 1 | P-5.4 | by 22 Dec 2026 |
| A-002 | V5-02 (P0) | Witness confirmation on the actual objective over a step grid: feasibility, decrease beyond the noise floor, quadratic scaling, first-order residual; linear-scaling decreases fail first order | 2b | none named | by 22 Dec 2026 |
| A-003 | V5-03, V5-13 (P0/P1) | One normalized objective f̃ = χ²/m with a count-based scale; zero-cost and noiseless cases; initial-cost normalization removed; ECnoise floor; invariance test P-2.10 | 2b, 2c | P-2.10 | by 22 Dec 2026 |
| A-004 | V5-04 (P0) | `uncertainty` split into `method` (synthetic) and `predictive` (real data, sealed set via P-5.3); use table updated | §3, 2d, 5e | P-5.3 | by 22 Dec 2026 |
| A-005 | V5-05 (P0) | Test A (belief-induced, the treatment) separated from Test B (training support, the validity check); fallback triggers on B only | 6C | none named | by 22 Dec 2026 |
| A-006 | V5-06 | Estimation order: segments → initial fit → VAR → innovations → Ledoit–Wolf per regime → same filter on residuals and Jacobian → refit; state-space model for irregular sampling; P-2.11 | 2c | P-2.11 | by 22 Dec 2026 |
| A-007 | V5-07 | Scale and uncertainty influence against engineering thresholds; prediction-critical weak directions fail the identifiability gate | 2d, 2c, 2e | none named | by 22 Dec 2026 |
| A-008 | V5-08, V5-09 | Wrench residuals normalized by axis authority before priorities; P-6.16; the full thrust-inversion contract restored, with declared round-trip tolerances (P-6.13) | 6A | P-6.16, P-6.13 | by 22 Dec 2026 |
| A-009 | V5-10 | FleetEnv integration acceptance P-6.15, six criteria | 6B, §3 | P-6.15 | by 22 Dec 2026 |
| A-010 | V5-12 (fleet) | Fixed-benchmark vs scenario-population estimands; pigeonhole bootstrap for the population | 6D | none named | by 22 Dec 2026 |
| A-011 | V5-11 | RNG key includes episode, event and draw; SHA-256 key derivation; event identity for policy-caused events; four-part P-6.14 | 6C | P-6.14 | by 22 Dec 2026 |
| A-012 | V5-12 (compat) | Versioned golden suites per capability and backend; P-4.5; refusal at load | Phase 4, §3 | P-4.5 | by 22 Dec 2026 |
| A-013 | §3 of review | Sustained N checked to 5,000 (values unchanged); m = 24 and 48 added; fit-cost table; strata as the main cost lever | 2d, Appendix A | none named | by 22 Dec 2026 |
| A-014 | V5-14 | Document manifest and P-0.1; plan hash in the ledger; Appendix A committed as its own script | Header, Phase 0 | P-0.1 | by 22 Dec 2026 |

## v6 → v6.1 (sixth review): amendments A-015 to A-029

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-015 | P0-1, V6-07 | `chi2_data`, `prior_penalty` and `normalized_optimization_objective` kept separate; f̃_opt no longer called reduced χ²; reduced χ² reported with p_eff degrees of freedom; P-2.10 restated as equivalence with s_f′ = c·s_f; restart rule renamed a cost-equivalence tolerance | 2b, 2c, 2e | P-2.10 | by 22 Dec 2026 |
| A-016 | V6-08 | m counted after masked rows, VAR lag rows and channel exclusions; tested in P-2.11 | 2b, 2c | P-2.11 | by 22 Dec 2026 |
| A-017 | V6-09 | Newton decrement only on a positive-definite free subspace, else `unavailable`, never a verdict input | 2b | none named | by 22 Dec 2026 |
| A-018 | V6-02 | Discrepancy check (residual predictability from motion and command; independent noise floor); new residual-adequacy fit gate; P-2.12 | 2c, 2e | P-2.12 | by 22 Dec 2026 |
| A-019 | P0-2 | One joint conformal score, envelope × all outputs × all horizons; exact per-window score; Option B with split α; within-session vs across-session stated | 5e | none named | by 22 Dec 2026 |
| A-020 | P0-3 | P-5.3 tests Zₖ = 1{Sₖ ≤ q} by exact binomial over independent sessions; windows never counted as units; power table | 5e, §14 #15 | P-5.3 | by 22 Dec 2026 |
| A-021 | P0-4 | P-3.6 restricted to roll/pitch minimum and reduced-attitude (ν, tilt) stability; no position or heading stability claimed for a neutrally buoyant free vehicle | Phase 3 | P-3.6 | by 22 Dec 2026 |
| A-022 | P0-5 | Inversion contract numbered IC-1 to IC-10 with tests, quantization made explicit | 6A | none named | by 22 Dec 2026 |
| A-023 | V6-01 | Internal predictive-uncertainty use needs `uncertainty.predictive ≥ EXPLORATORY` too | §3 | none named | by 22 Dec 2026 |
| A-024 | V6-03, V6-04 | Positive and negative axis authority computed separately; all allocator tolerances in normalized wrench coordinates | 6A | none named | by 22 Dec 2026 |
| A-025 | V6-05, V6-10 | Golden-case reference provenance; `self_reference` cases guard change only; each supported capability needs an independent case | Phase 4 | none named | by 22 Dec 2026 |
| A-026 | V6-06 | Disjoint pilot and confirmatory scenario sets; confirmatory seed committed after the sampler freezes | 6D | none named | by 22 Dec 2026 |
| A-027 | V6-11 | Legacy fleet benchmark: `HISTORICAL_REFERENCE` and `historical_consistency`, never called reproduction | 6B | none named | by 22 Dec 2026 |
| A-028 | §4 of review | T2 family and strata hashed in the preregistration before any synthetic fit; hard outputs can't be dropped | 2d | none named | by 22 Dec 2026 |
| A-029 | §6 of review | Phase 0 adds the pinned environment and the bundle schema skeleton; Phase 1 and 2a named as next | Phase 0 | none named | by 22 Dec 2026 |

## v6.1 → v7 (seventh review): amendments A-030 to A-037

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-030 | Reused variable m | m_data (whitened innovations) and M_family (T2 family size), defined once in §0 and used everywhere | §0, 2b, 2c, 2d, §14, Appendix A | none named | by 22 Dec 2026 |
| A-031 | Standard BlueROV2 actuation claim | Controllable axes computed from B; the "no pitch and roll" sentence withdrawn (the standard frame is expected to have roll); P-6.17 | 6A | P-6.17 | by 22 Dec 2026 |
| A-032 | Neutral-buoyancy theorem | P-3.6 requires W = B exactly; a measured tolerance only labels the vehicle `approximately_neutral`; W ≠ B test added | Phase 3 | P-3.6 | by 22 Dec 2026 |
| A-033 | Within-session percentile | All percentiles, quantiles and medians are nearest-rank order statistics (⌈q·n⌉-th smallest); minimum 10 windows per scored session; P-0.2 | §0, 5e, 6C, Phase 0 | P-0.2 | by 22 Dec 2026 |
| A-034 | Discrepancy-test multiplicity | Max-statistic (Westfall–Young) cyclic-shift permutation test across channels; flag needs adjusted significance and R² > R²*; Holm on the noise-floor ratio; leave-one-session-out CV | 2c, P-2.12, §14 #16 | P-2.12 | by 22 Dec 2026 |
| A-035 | Effective degrees of freedom | p_eff labelled a local linear-Gaussian approximation; strongly active coordinates removed, weakly active kept; `undefined` / `insufficient_dof` handling that blocks `FIT_ACCEPTED` | 2b | none named | by 22 Dec 2026 |
| A-036 | Appendix A defensiveness | `sustained_n()` handles an empty failing set and returns None when no sustained value exists within n_max; `first_n()` is bounded | Appendix A | none named | by 22 Dec 2026 |
| A-037 | Edition | v7 consolidation; P-0.1 manifest also checks the notation block | Header, §16 | P-0.1 | by 22 Dec 2026 |

## v7 → v7.1 (eighth review): amendments A-038 to A-044

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-038 | Cyclic-shift validity; P-2.12 criterion | Residuals shifted, features fixed; per-segment validity conditions and stationarity screen; same offset for all channels; full refit for each of B = 1,000 permutations; (b+1)/(B+1) p-values; Holm for strong family-wise control; `NOT_ASSESSED` fallback and `residual_nonstationary` records; P-2.12 as a quantitative Monte Carlo with Clopper–Pearson rules | 2c, 2e, §14 #16 #19 | P-2.12 | by 22 Dec 2026 |
| A-039 | Noise-floor confidence bound | Floor source recorded (hover, bench, spec); stationary block bootstrap of numerator and denominator, with block length from squared innovations; Holm | 2c | none named | by 22 Dec 2026 |
| A-040 | `nearest_rank()` input contract | Rejects empty input, q outside [0, 1], non-finite and non-numeric values; tie test; banned-API lint | §0, Phase 0, Appendix A | none named | by 22 Dec 2026 |
| A-041 | State-space branch verification | Continuous-time model with Van Loan discretization at each Δt; segment reinitialization; partial-measurement updates; same filter on the Jacobian; P-2.11b (the VAR tests become P-2.11a) | 2c, 2e | P-2.11b, P-2.11a | by 22 Dec 2026 |
| A-042 | Singular p_eff; reduced χ² interpretation | PSD prior check; thresholded pseudoinverse with recorded rank and cutoff; `unavailable` when unstable; reduced χ² labelled a conditional plug-in diagnostic; full-procedure parametric bootstrap; ν_min = max(10, 10·p_eff) | 2b | none named | by 22 Dec 2026 |
| A-043 | Cloud as the authoritative platform | §2c: Cloud Build T1, Cloud Batch T2/T3, image digests, clean-revision rule, job schema with cost, concurrency, retry and integrity fields, manifests, two projects with quotas, least-privilege IAM, write-once results, cloud data governance; P-0.3 to P-0.7; Phase 4's authoritative environment, P-4.6 and P-4.7 | §2, §2a, §2c, Phase 0, Phase 4, 5a, §12, §14 | P-0.3 to P-0.7, P-4.6, P-4.7 | by 22 Dec 2026 |
| A-044 | Conformal windows and missing data | Window construction, whole-window validity, session eligibility, missingness audit that can shrink scope, sealed-exclusion limit | 5e, §14 #20 | none named | by 22 Dec 2026 |

## v7.1 → v7.2 (ninth review): amendments A-045 to A-050

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-045 | The shift test was not an exact randomization test; mechanical dependence from measured features | Cross-fitted residuals (K = 5 by session); standardized innovations as the tested series; feature classes `exogenous`, `lagged_measured`, forbidden; the complete cyclic group including the identity; assumption A_CI stated, with diagnostics that support but don't prove it; validity labels `exact_under_A_CI` / `approximate` / `not_assessed`; one Holm family over both checks; P-2.13 | 2c, 2e, §14 #16 #21 | P-2.13 | by 22 Dec 2026 |
| A-046 | Coverage denominator; causal initial state; irregular tolerance; deterministic scope reduction | Guarantee stated on valid, in-scope windows of eligible sessions, with valid fractions and the 0.9·f_k floor reported; forward-only initial state; τ_j = ½ local per-channel median interval, evaluation at the actual sample time; preregistered envelope cells with a fixed in-scope rule; P-5.5 | 5e, §14 #13 #20 | P-5.5 | by 22 Dec 2026 |
| A-047 | The build-time label broke digest reproducibility | Deterministic build (commit-time `SOURCE_DATE_EPOCH`, rewritten layer timestamps, no attestations in the image, hash-based `.pyc`, pinned packages); only deterministic labels; build time in an external record; P-0.8 | §2c, §12 | P-0.8 | by 22 Dec 2026 |
| A-048 | No enforced total-spend limit; agents could use human credentials | E (forecast) vs W (enforced worst case) vs deadline vs monthly allowance; watchdog with heartbeat; spend records; concurrent-job limit; separate agent user and identity; approval-required studies trigger, nobody impersonates the studies submitter; P-0.4, P-0.5, P-0.9, P-0.10 | §2c, Phase 0, §12, §14 #17 #22 #23 | P-0.4, P-0.5, P-0.9, P-0.10 | by 22 Dec 2026 |
| A-049 | Write-once outputs made a crashed task unretryable | Attempt-specific prefixes; `COMPLETE.json` as the single create-only commit; concurrent-attempt rule; orphan handling; sequence-numbered immutable checkpoints; P-0.7 rewritten | §2c | P-0.7 | by 22 Dec 2026 |
| A-050 | P-2.12 workload; reuse of S2; routing rule | Power from the same 3,000 S2 datasets; Besag–Clifford sequential p-values; workload table (32,000 calibrations dominate); pilot inside the confirmatory sequence; preregistered fallback sizes with their operating characteristics; exact routing rule (lower bound ≥ 0.90) | 2c, 2e, §14 #19, Appendix A | P-2.12 | by 22 Dec 2026 |

## v7.2 → v8 (tenth review): amendments A-051 to A-057

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-051 | Pooled cross-fit residuals weren't jointly exchangeable; ℓ_dep undefined | Tests within each fold, exact conditionally on the training folds; 2·mean merge, valid under any dependence; B_max 2,000 so Holm stays reachable; parameter error handled through ρ_c; an optional diagnostic-session design; dependence horizons τ_η, H_est (finite by restart), H_ctrl, D(t) and E(s₀) defined, with the admissibility rule min D(t) > s₀ + τ_η | 2c, P-2.13, §14 #16 #24 | P-2.13 | by 22 Dec 2026 |
| A-052 | The scope was chosen using C, the calibration set | In-scope cells from P alone (or a separate screening set), frozen before any calibration score; C's missingness reported as scope warnings only | 5e, P-5.5, §14 #20 | P-5.5 | by 22 Dec 2026 |
| A-053 | The approximate-label rule pointed the wrong way | Every label must pass an upper-bound rule (U(N_ℓ) from the size table) and a power rule; too few datasets means the label can't pass | 2c, P-2.12 | P-2.12 | by 22 Dec 2026 |
| A-054 | A 9% inflation isn't a bound; hover floors contain real motion | V_param from fold-specific prediction covariance at each operating point, or a bootstrap of the whole cross-fitting; no fixed factor; floor sources `reference_hover`, `redundant_hover` (three-cornered hat), `spectral_hover`; plain hover dropped; P-2.14 | 2c, 2e | P-2.14 | by 22 Dec 2026 |
| A-055 | The allowance check had a race; W wasn't a complete dollar bound | A single coordinator is the only job creator; atomic Firestore reservations of cost and slots, with leases and release; W from VM lifetime, disks, accelerators, logging, storage and network; L_watch measured; spend-rate bound from quotas and a contingency reserve; P-0.11 | §2c, Phase 0, §12 | P-0.11 | by 22 Dec 2026 |
| A-056 | Trial credit isn't monthly; trigger editing; build toolchain | Trial-lifetime allowance on the Free Trial; the agent holds neither Cloud Build Editor nor Approver, tested in P-0.9; `toolchain.lock` pins step images, BuildKit, frontend and uv, with an unpinned-image lint | §2c, §14 #17 | P-0.9 | by 22 Dec 2026 |
| A-057 | Workload assumed the exact-null expectation everywhere | Expected and worst case separated; VARMA cases and secondary-feature tests budgeted at the worst case; planning ≈ 373 million and worst ≈ 504 million refits | 2e, Appendix A | none named | by 22 Dec 2026 |

## v8 → v8.1 (eleventh review): amendments A-058 to A-063

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-058 | Rotating a session's segments independently needs joint invariance; H_ctrl defined but not used for logged commands | Condition A_CI-joint, conditional on session constants; exact in the VAR branch, a guard band and an `approximate` label in the state-space branch, or one segment per session; junction diagnostic; full transitive dependency M(f, s) of logged commands from the controller's input timestamps, with rejection when it can't be reconstructed | 2c, P-2.13 | P-2.13 | by 22 Dec 2026 |
| A-059 | Bootstrap bound underspecified; variance isn't bias; three sensors can't test correlation; a flat spectrum doesn't show white noise | Bootstrap specified with its Monte Carlo upper bound; the bound's own coverage tested; bias estimated and added to ρ_c, or `NOT_ASSESSED` at bounds and weak directions; ρ_max cap; `redundant_hover` needs ≥ 4 sensors, a test for uneven correlation and an allowance for shared noise; Allan-variance low-frequency terms for `spectral_hover` | 2c, P-2.14, §14 #16 | P-2.14 | by 22 Dec 2026 |
| A-060 | The agent could read datasets through `sa-ci-submit` | Submitters have no data access; data tiers; per-job downscoped input tokens; P-0.12 before any partner upload | §2c, 5a, Phase 0 | P-0.12 | by 22 Dec 2026 |
| A-061 | A lost create response released a live job's reservation | Deterministic job name, idempotent creation, reconcile by name before release, two confirmed absences, fail closed; fault-injection tests | §2c, P-0.11 | P-0.11 | by 22 Dec 2026 |
| A-062 | VM packing assumed; label-only reconciliation; the outage reserve depended on a person | One task per VM and N_vm = min(tasks, parallelism), checked against Batch; resource allowlist; per-service attribution and a project-level check; in-task deadline guard; heartbeat gate; r_max on whole-machine prices; automatic and human protections separated; P-0.13 | §2c, §12, §14 #17 #22 | P-0.13 | by 22 Dec 2026 |
| A-063 | Tolerances read as a demonstrated 5% | Nominal level and acceptance tolerance kept apart in P-2.12, the gate and the bundle | 2c, 2e | P-2.12 | by 22 Dec 2026 |

## v8.1 → v8.2 (twelfth review and your archive request): amendments A-064 to A-070

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-064 | P-2.14 claimed 95% coverage but accepted 90% | The review's option B: nominal 99%, demonstrated minimum 95% (lower bound ≥ 0.95; 484 of 500), sized for power 0.974 at a true 0.98 | 2c, P-2.14 | P-2.14 | by 22 Dec 2026 |
| A-065 | The estimated bias had no upper bound | The bound now covers the actual squared parameter error in the dataset, variance and bias together, plus a worst-case term for the prior; per-cell limits over the scope | 2c, P-2.14, §14 #16 | P-2.14 | by 22 Dec 2026 |
| A-066 | A nonsignificant diagnostic isn't evidence; uncorrelated isn't independent | Screens and equivalence tests separated; E1–E3 with margins justified by P-2.15; the exact label needs one segment per session | 2c, P-2.12, P-2.15 | P-2.15, P-2.12 | by 22 Dec 2026 |
| A-067 | No test that one job can't read another's token | A runner account leased to one job at a time; tokens handed over directly, never stored; outputs isolated too; the cross-job tests | §2c, P-0.12 | P-0.12 | by 22 Dec 2026 |
| A-068 | Disks, requests and log retention not fully priced | New disks only; orphan sweep; object and request limits; 30-day log retention; no hidden checkpoint versions; clean-up failures can't be silent | §2c, P-0.13 | P-0.13 | by 22 Dec 2026 |
| A-069 | **Your request:** export all the data to the external drive | The archive: verified export of everything, a second copy, encrypted volumes, monthly check, quarterly restore test, an export deadline before the trial ends | §2d, P-0.14, §14 #25 | P-0.14 | by 22 Dec 2026 |
| A-070 | "Do not let the cloud infrastructure become the project" | The platform's scope is frozen after P-0.14; Phase 1 and the T1 fixes don't wait for it | Phase 0, §11 | P-0.14 | by 22 Dec 2026 |

## v8.2 → v8.3 (thirteenth review and your data sources): amendments A-071 to A-078

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-071 | The archive account couldn't read what the archive promised to keep | Separate open and restricted archive accounts, with exact permissions; ciphertext yes, key never; reads logged; restricted results in their own bucket | §2c, §2d, P-0.14 | P-0.14 | by 22 Dec 2026 |
| A-072 | Deletion requests conflicted with retention | Four classes of data; no retention or lock on any bucket that may hold partner data; the full deletion order across cloud and both drives; tombstones; what happens to claims | §2c, §2d, P-0.15, §14 #28 | P-0.15 | by 22 Dec 2026 |
| A-073 | The prior's 95% region is an assumption | Stated as a condition; a prior-conflict check; a sensitivity report; a test with a wrong prior | 2c, P-2.14 | P-2.14 | by 22 Dec 2026 |
| A-074 | Marginal and simultaneous coverage not distinguished | One simultaneous bound over all channels, another over all channels and cells; joint coverage is what P-2.14 tests; marginal figures labelled | 2c, P-2.14 | P-2.14 | by 22 Dec 2026 |
| A-075 | The 99% level read as a guarantee | Nominal, demonstrated and real-vehicle statements kept apart, in four bundle fields | 2c, bundle | none named | by 22 Dec 2026 |
| A-076 | Refresh prices before each deployment | A 30-day age limit enforced by the coordinator, and a refresh before every large study | §2c, P-0.4 | P-0.4 | by 22 Dec 2026 |
| A-077 | **Your request:** widen the data | The registry, seven gates, use classes, sealing before looking, the ranked list, and the multi-vehicle study | §2e, P-1.9 to P-1.11, P-5.6 | P-1.9 to P-1.11, P-5.6 | by 22 Dec 2026 |
| A-078 | "Freeze the specification and start implementation" | The ordered Phase 0 work list | Phase 0 | none named | by 22 Dec 2026 |

## v8.3 → v8.4 (fourteenth review, freeze edition): amendments A-079 to A-083

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-079 | The reference dataset has no licence | An explicit blocker on outside use that follows everything derived; the list of what rests on it; a deadline; a replacement already running as a second baseline | §2e, P-0.16, Phase 0, 5a, Phase 7, §14 #26 | P-0.16 | by 22 Dec 2026 |
| A-080 | P-5.6 said vehicles but listed sources | V counts unique `vehicle_id`s; configurations nest inside a vehicle; designs counted separately; unclear identity is counted both ways and the lower bound reported | §2e, P-1.12, P-5.6 | P-5.6, P-1.12 | by 22 Dec 2026 |
| A-081 | NTNU's licence may cover only software | `licence_scope` in gate G2; NTNU, KTH and Narwhal pending until their owners confirm | §2e, P-1.9, §14 #29 | P-1.9 | by 22 Dec 2026 |
| A-082 | The partner's flight logs weren't in the registry | A record for every dataset already held, with partner details kept private | §2e, P-1.9, §14 #30 | P-1.9 | by 22 Dec 2026 |
| A-083 | Source counts aren't strength of generality | Fixed wording, banned counts, and a check | §2e, Phase 7, P-7.1 | P-7.1 | by 22 Dec 2026 |

## v8.4 → v8.5 (your decisions of 22 Dec 2026): amendments A-084 and A-085

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-084 | "This is the only drive I have, so make that work" | The second copy is an encrypted copy in Google Cloud Storage, in a separate project no job can touch, with per-partner keys kept off the cloud; a small third copy on the Mac; the account upgraded to paid before the trial ends | §2c, §2d, P-0.15, Phase 0, §14 #25 | P-0.15 | 22 Dec 2026 |
| A-085 | "It is not commercial use, it is just testing", and you may use both partners' data | Internal testing on the reference and partner data goes ahead now, in the cloud too. Emails and written terms move to before the first outside use. Results still can't leave the project until then | §2c, §2e, 5a, §11, §14 #26, #29, #30 | none named | 22 Dec 2026 |

## v8.5 → v8.6 (two independent reviews; fixes only): amendments A-086 to A-089

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-086 | Three tests sized per claim but judged all together, so a correct method would usually fail | P-2.6 sized for the whole family (560 / 504 / 459); P-2.14 at 600 datasets; P-5.3 sized with n_C, α, n_S and p_req together; the bundle's coverage field reworded; VALIDATED described as an intersection-union test | 2d, P-2.14, 5e, §14 #3, #15, Appendix A | P-2.6, P-2.14, P-5.3 | 22 Dec 2026 |
| A-087 | The lint fails on day one; HoloOcean can't be in the image; the Free Trial's limits; small text errors | Baseline-mode lint; HoloOcean as development evidence; large T2 studies wait for the paid account; the audit stored with its hash; the F-06 line reference; merge enforcement described as not adopted | §0, §2c, Phase 0, Phase 4 | none named | 22 Dec 2026 |
| A-088 | The password manager is a single point of failure for both copies | Its recovery kit kept off-site | §2d | none named | 22 Dec 2026 |
| A-089 | Fresh data and the fit gate | The plan states that Phase 5 needs at least 29 new sessions, that none exist, and that `FIT_CONDITIONAL` is the likely first rating | 5a | none named | 22 Dec 2026 |

## v8.6 → v8.7 (your decision of 25 Dec 2026): amendment A-090

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-090 | "Never go over the 300 dollar limit of the free trial. Only use the free trial credits under no circumstances" | No paid spending: the kill switch (#22) is built on the whole billing account (gross stop at $250, net stop at $0.01); decisions #9, #17 and #22 taken at their defaults; large studies sized to the remaining credit; the cloud copy of the archive is temporary | §0, §2c, §2d, Phase 0 step 1, §14 #9, #17, #22, #25 | none named | 25 Dec 2026 |

## v8.7 → v8.8 (your decisions of 26 Dec 2026): amendments A-091 and A-092

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-091 | Building step 6 (T0-07): §2c moved the working buckets to `strathe-store` so a kill switch on the compute projects couldn't touch stored results, but the switch built under A-090 stops **every** project, `strathe-store` included; and §2d lets only the archive accounts write in `strathe-store` | The working buckets stay in the compute projects: the open ones in `strathe-ci`, the restricted ones and the checkpoints in `strathe-studies`. `strathe-store` holds only the archive. A working bucket never counts as an archive copy; a result is protected only once it is on the drive and in the `strathe-store` archive | §0, §2c, §2d, Phase 0 | none named | 26 Dec 2026 |
| A-092 | The orchestrator's review of T0-05: `nearest_rank(range(1, 21), 1 - 0.95)` returned the 2nd value, not the 1st, because q·n was computed in floating point; 1,263 of 610,610 three-decimal cases were wrong, and an int of 10⁴⁰⁰ raised `OverflowError` | The rank is computed in exact rational arithmetic. A float q is taken as the nearest three-decimal level when within 10⁻¹² of one, otherwise refused; ints and `Fraction`s are exact. All 614,614 cases checked give the hand rank, for n up to 10⁷ | §0, Phase 0 (P-0.2), Appendix A | P-0.2 | 26 Dec 2026 |

## v8.8 → v8.9 (your decision of 26 Dec 2026): amendment A-093

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-093 | You made the repository public on 26 Dec 2026 and said it stays public: "Yes, partners agreed" | Both partners agreed to be named, and to the partner-derived results already in tracked files being public. Partner and vehicle names and those results may stay in the repository, and T0-18 (the name scrub) is dropped. **Unchanged:** raw partner data, session lists, file names, counts and hashes stay out of Git (A-082) and are encrypted in the archive (A-084); registry records keep the codes `partner_a` and `partner_b`; a new result resting on partner data still leaves the project only with that partner's agreement for it (A-085). The partners' written agreement is kept in the private record | §2e, §11, A-082, A-085, T0-18 | none named | 26 Dec 2026 |

## v8.9 → v8.10 (your decisions of 26 Dec 2026): amendments A-094 and A-095

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-094 | "Approve A-094", on the orchestrator's terms. The plan contradicted itself: §2d lets only `sa-archive-open` and `sa-archive-restricted` write to `strathe-store`, but Phase 0 makes the first cloud copy before those accounts exist | **The first copy only** is made with your own login (`gcloud auth application-default login`), using only `scripts/archive/archive_copy.py` (T0-01), and the login is revoked straight afterwards (`gcloud auth application-default revoke`). Nothing else is written to `strathe-store` with your login. Once the two accounts exist, the whole first copy is checked again through them: each object read back by the account that will own it and compared with the manifest on the Mac, where restricted objects are decrypted with your keys, since `sa-archive-restricted` can't decrypt. Reading everything back costs about as much as the uploads, plus retrieval and download per GB, so it is priced before it runs (A-076) | §2d, Phase 0 (step 1), §11, T0-01 | none named | 26 Dec 2026 |
| A-095 | "Option 1": what you already have is enough for the first copy; you confirmed that both written agreements cover an encrypted copy in Google Cloud. §2d lets partner data into the archive only once its data-rights record says `archive_copies: allowed`, and A-060 (with A-067 and A-072) forbids any partner upload before P-0.12; the records come with T0-04 and P-0.12 with T0-13, both after the first copy | The first copy (T0-01) includes both partners' data, **encrypted on the Mac with that partner's own key**, before their records exist and before P-0.12. The permission is A-085 (internal testing on both partners' data, in the cloud too) and A-093 (both partners agreed to be named). This copy differs from the uploads A-060 guards: it goes to `strathe-store`, not `strathe-data-partner`; it is encrypted on the Mac with each partner's own key, which never reaches the cloud; and no agent, job or runner has any role in `strathe-store`, so the access paths P-0.12 tests don't reach it. A-060, A-067 and A-072 stand for every other partner upload. When T0-04 writes each partner's record, it says `archive_copies: allowed` only if that partner's written agreement covers archive copies, citing the agreement's date and SHA-256, and counts this copy. If the agreement doesn't cover them, or the partner later refuses, its key is destroyed (§2d), which makes its cloud copy unreadable. Nothing else changes: raw partner data stay out of Git (A-082), and new partner-derived results still leave the project only with that partner's agreement (A-085) | §2c, §2d, Phase 0 (step 1 and the note after the steps), §11, T0-01, T0-04 | P-0.12 | 26 Dec 2026 |

## v8.10 → v8.11 (your decision of 26 Dec 2026): amendment A-096

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-096 | You decided both questions from T0-15A's log on 26 Dec 2026. §2d put a deleted file's hashes in `data_registry/deletions/`, which is in Git and public, while A-082 and A-093 keep partner hashes out of Git; and it didn't say what happens to the partner's entries in `MANIFEST.sha256` | **The full deletion record is private.** The tombstone (object hashes, jobs, places) is kept on your private restricted volume, never in Git. The file in Git, `data_registry/deletions/<request_id>.yaml`, keeps only the request ID, the status, the dates, the affected claims, and whether a private record exists. If the agreement forbids keeping hashes, no private record is kept. The export, the monthly check and a restore stop if the Git file names a private record that is missing or unreadable, because going on could bring deleted data back. **The partner's entries leave `MANIFEST.sha256`,** and every copy of it, on the drive and in the cloud copy; everyone else's entries stay unchanged. P-0.15 tests both | §2d, P-0.15, A-072, T0-14A, T0-15A | P-0.15 | 26 Dec 2026 |

## v8.11 → v8.12 (your decisions of 26 Dec 2026): amendment A-097

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-097 | Owner inbox #7, answers 2 and 3, of 26 Dec 2026. §2a ran T1 on every pushed PR head, which spends the trial credit on heads that can't be merged yet; nothing tracked what the builds cost against decision #17's $15; and a second build of one commit would have written to the first one's report folder, whose objects can't be replaced | **`strathe-t1` is built only when the owner's session asks for it,** by commenting `/gcbrun` on the PR, on a head whose review has no open finding, whose independent run has passed and is logged, and whose GitHub check `test` has passed. Agents never write `/gcbrun` in a pull request, not even as an example. All agents share one GitHub login, so this is a procedure, not a technical limit; a breach is logged at once. **Each build's cost goes into a running total in the proof ledger,** against the $15 for shared overhead (#17). The owner's session gives each figure from `build.json`. At $10 no further build is started and the owner's session is told. No build is free: Google's free build minutes are for another machine type. **Each build has its own report folder,** `results/ci/<sha>/<build id>/` | §2a, §2c, §14 #17, `CLAUDE.md`, `proofs/LEDGER.md` | none named | 26 Dec 2026 |

## v8.12 → v8.13 (your decisions of 26 Dec 2026): amendments A-098 and A-099

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-098 | Owner inbox #13 and #14 of 26 Dec 2026. Enabling Cloud Build in `strathe-ci` gave its older account, `{number}@cloudbuild.gserviceaccount.com`, Google's role `roles/cloudbuild.builds.builder`, which can change and delete stored objects and upload images. §2c didn't list the account, but every triggered build needs it: Google's triggers use it to create the build, even when the build runs as `sa-build` | **The older Cloud Build account is in §2c's table, with our own role `stratheBuildStarter` in place of Google's.** The role has one permission, `cloudbuild.builds.create`, the one that Google says the account must keep. `apply.py` creates and grants it, reads both back, and only then removes `roles/cloudbuild.builds.builder`. `check.py` fails if the role allows anything else, if another member holds it, or if Google's role is back. **This goes against a warning from Google:** "Don't remove the IAM roles from the legacy Cloud Build service account". The reason is this plan's least privilege, and Google's own advice to replace the role with one that has fewer permissions, where possible. If one permission isn't enough, the first real triggered build fails with a permission error and nothing starts. Then only the permission named in that error is added, after a review; `builds.builder` never comes back | §2c, `infra/projects/` | none named | 26 Dec 2026 |
| A-099 | Two wrong paths in §2c, found by the statistician in T0-29 and confirmed by the orchestrator on 26 Dec 2026. Everywhere else, the plan puts job files under `results/<job_id>/` and the ledger's files under `ledger/`, inside the results bucket | **Two paths are corrected; no rule changes.** Ledger entries cite `gs://strathe-results/results/<job_id>/manifest.json`; the folder `results/` was missing. `sa-archive-open` creates its receipts under `ledger/archive/` in `strathe-results`, beside `ledger/spend/`, not under `results/ledger/archive/`: with its permission on that folder, every export would have stopped at its receipt. All other storage paths in the plan were looked through, and none has the same slip | §2c | none named | 26 Dec 2026 |

## v8.13 → v8.14 (your decision of 27 Dec 2026): amendment A-100

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-100 | Your approval of 27 Dec 2026 of the orchestrator's two proposals. The statistician found both gaps while writing T0-11D: §6C doesn't say how a job seed and a task index fill its key, how the key is encoded, which bits of the hash are used, or how a task gets one whole number from it; and §2c's token couldn't read the job's own results, which a retry after the commit and the finalization must do | **1. The seed rule `philox-6c` is exact:** the fields (job seed, task index, `"task_seed"`, 0, 0, 0, 0) as a JSON array without spaces, the first 16 bytes of its SHA-256 as the big-endian key of NumPy's Philox, and the first `random_raw()` value as the task seed. Two test values are given; the orchestrator and the statistician computed them separately. **2. A task's token may also read and list its own job's `results/<job_id>/`,** and list its own checkpoints and its declared input folders. It still reaches nothing of another job, and can't overwrite or delete. The coordinators' accounts may therefore read and list `results/` and `checkpoints/`, because a token can't allow more than the account that issues it. P-0.12 now also tries to list another job's files. No job has run yet, so no result is affected | §2c, Phase 0 (P-0.12) | P-0.12 | 27 Dec 2026 |

## v8.14 → v8.15 (your decisions of 26 and 27 Dec 2026): amendment A-101

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-101 | Your decisions. Points 1 and 2: 26 Dec 2026 (owner inbox #17 and #16). Points 3 to 6, the public hash in point 1 with its limit, four of the data-engineer's choices, and a record for every job: 27 Dec 2026 (owner inbox #35). **#35 doesn't mention these, so your yes to merging has to cover them:** point 7 (a study is requested by a tag, and an approval counts once and for one job); four corrections from the platform-engineer's independent run (who starts the finalization and when, how a person gives the price of a resource without one, when the slot is released, where the cost of an unregistered job is counted); and the name and outcomes of `NO_MANIFEST.json`. The gaps were found in the reviews and logs of T0-10A, T0-11A, T0-11D, T0-11E and T0-12A | **1. Partner data:** a job definition in Git names a partner dataset by its registry code only. The addresses and hashes are in a private list per job, which your side writes in `strathe-studies`; the studies coordinator merges it and keeps the full definition and manifest in the restricted bucket. A partner's deletion request finds and deletes both, by the codes in their metadata. The public ledger may give one hash for such a job, that of its whole manifest, and only for a claim that the partner has agreed to publish. **2. Actual cost** goes into the create-only `ledger/actual/<job_id>.json`; the manifest may say `null`. The billing export is read-only to the coordinators, free at the expected size, and turned on before the first job. **3. A reservation keeps** the definition's SHA-256, machine, disks, `vm_overhead`, `max_cost_usd_hard` and the leased runner account, so a changed definition is refused. **4. A forgotten resource** is recorded by the watchdog and charged by the coordinator before its next reservation, each hour once; one without a price stops new reservations until a reviewed change gives it. **5. `sa-watchdog` also writes** `cancellations/`, `incidents/`, reservations and the budget document, and the plan says which part of that limit is code and not a permission. **6. The finalization** runs in a second Batch job of the same reservation, after the watchdog has recorded that the first one's VMs and disks are gone, and until the same deadline, so W already covers it; the planned duration counts one more round, and E one more task. A job that ends without a manifest gets the record `NO_MANIFEST.json` instead, and is never citable. **7. A study is requested by pushing a tag, never by invoking the trigger,** because Google's one permission for that also allows editing the trigger and switching its approval off. No agent can hold it in `strathe-studies`, and the build's steps are stored in the trigger. The coordinator looks up the build itself, so your approval counts once, and only for the job in the commit you approved. No job has run yet, and no trigger exists, so nothing is affected | §2c, §2d, P-0.4, P-0.9, P-0.15 | P-0.3, P-0.4, P-0.5, P-0.9, P-0.11, P-0.12, P-0.13, P-0.15, P-4.7 | 27 Dec 2026 |

## v8.15 → v8.16 (your decision of 27 Dec 2026): amendment A-102

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-102 | Your two yeses of 27 Dec 2026 to the orchestrator's proposals: (a) to (d) in owner inbox #38, (e) in #40. (a) and (b) come from the physics-engineer's break hunt on the watchdog, (c) from the platform-engineer's note, (d) from the review of A-101's record for every job, (e) from the physics-engineer's break hunt on `cost.py` | **(a) The ceiling:** the coordinator also refuses a `max_cost_usd_hard` that isn't above N_vm × `max_wall_clock` × (machine + disks) × (1 + `vm_overhead`), and says how high it must be. This check doesn't change W. The watchdog's accrued cost holds the overhead and W doesn't, so a ceiling equal to W could stop a healthy long job. The example of what the accrued-cost check catches changes with it: a boot loop within N_vm VMs now meets the deadline first. **(b) P-0.10:** the watchdog of `strathe-ci` gets one setting that names one test job and a lower ceiling for it. It can only cancel earlier, and is refused for `strathe-studies`. **(c)** The coordinators' accounts also read `cancellations/`. **(d) A job cancelled after its manifest was written** also gets `NO_MANIFEST.json`, before its reservation is closed, so that its folder doesn't look citable. That is one more object, with its bytes, and the limits keep both back; its requests were kept back already. **(e) W also counts the archive's cloud copy:** the archive's second download, one retrieval, and the copy's requests and storage for Google's 365-day minimum. The quarterly sample goes to the shared overhead. For 10 GiB of results that is about $1.85 and the requests. No job has run yet, so nothing is affected | §2c, P-0.4, P-0.10 | P-0.4, P-0.10 | 27 Dec 2026 |

## v8.16 → v8.17 (your decision of 27 Dec 2026): amendment A-103

| ID | Prompted by | Change | Where | Claims | Date |
|---|---|---|---|---|---|
| A-103 | Your two yeses of 27 Dec 2026 to the orchestrator's proposals: (a) to (e) and the question about `sa-build` in owner inbox #44, (f) to (m) with your limits in #45. (a) to (c) come from the statistician's work on T0-31, (d) from the physics-engineer's break hunt on `cloud_batch_runner.py`, (e) and (f) from the data-engineer's work on A-102 and A-103, (g) to (m) from the platform-engineer's reading for T0-11H. **What #45 didn't cover was approved later:** in owner inbox #47 (29 Dec 2026), the four timers and their $0.10 a month in (j), where #45 says two and $0; in (h), that the job's ID and the log files' names are checked by our code, where #45 asks for a condition; and two log files, the job's and its finalization's, where #45 says one. By the owner's session under the owner's open delegation of 29 Dec 2026 (#49): the file with the facts for the finalization, and an attempt's unknown ending | **(a) What a job's account may do besides asking for tokens:** report its state to Batch (`batch.states.report`), write log entries (`logging.logEntries.create`) and read images from the registry `strathe`, those of `strathe-studies` too. Without these no job runs. It still holds no storage right. **(b) Checkpoints in CI:** `strathe-ci` gets its own bucket, `strathe-checkpoints-ci`, with the same deletion after 30 days, because the only one was in `strathe-studies` and may hold what was made from partner data. **(c) The heartbeat** is also written to Firestore, and the coordinator reads it there. It may read no metrics, so it couldn't have refused on a stale heartbeat. No new right. **(d) The image must be one that T1 passed:** the runner and the coordinator also ask for a `build.json` of the commit that has `t1_exit` 0 and names the image's digest. The label and the green check alone would also let an image of a failed build run. The coordinators' row in the table of accounts names this purpose, for (k) too. It is no new right: they can already read `results/`. **(e) The actual cost** also counts the archive's cloud copy, with the terms of A-102 (e), from the manifest's bytes and objects. Otherwise money that is spent would return to the allowance. **(f) Studies:** only the coordinator's checks count, and the runner there sends the build's ID and nothing else. `sa-studies-submit` could read neither the label nor `build.json`, so the runner would have refused every study. **(g) The registry:** `sa-ci-submit` and the coordinators may read the one repository `strathe`, for the image's label. **(h) The job's logs:** the coordinators may read Batch's two logs, through one log view, and export into the folder of the job they finalize at most two files, the job's log and its finalization's (a Batch job of its own), each with the entries of that one Batch job only. Nobody could make these files, and the manifest needs them. The limits keep back each file that A-103 names: its object, its request and an upper bound on its bytes. Both logs together stay within `max_log_bytes`: the export stops there, and the file says that it was cut. **(i) Batch's record of each task:** the coordinators may read it (`batch.tasks.get`, `batch.tasks.list`). **(j) A timer** in each compute project calls the coordinator every 5 minutes, with an account that can do nothing else, `sa-coordinator-timer`. Without it, nobody would start a finalization or settle a cost. With the watchdog's two there are four timers, for $0.10 a month. **(k) A study's file and image:** `jobs/<job_id>.yaml` at the tag, and the image that the commit's green `build.json` files name; none or two different ones are refused. **(l) The approver's address** is set at the deployment and is in no file in Git; without it every study is refused. **(m) The heartbeat** is stale after 15 minutes, by Firestore's server time; a missing one and one from the future are stale too. **An attempt's ending may be unknown** in the manifest, and the manifest says which endings come from Batch. **The table of accounts:** `strathe-studies` has no `sa-build` until something there builds an image, and `sa-coordinator-timer` is new. No job has run yet, so nothing is affected | §2c, P-0.3, P-0.13 | P-0.3, P-0.13 | 27 Dec 2026 |
