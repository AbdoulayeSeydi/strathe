"""Every computed number in the plan. Run: python coverage_power.py"""
import math
import numpy as np
from scipy import stats

# --- P-2.6: exact-binomial power of the one-sided Clopper-Pearson acceptance test ---
def power(n, alpha, p_true=0.95, p_min=0.90):
    """P(lower one-sided (1-alpha) CP bound >= p_min) when coverage is p_true."""
    xs = np.arange(1, n + 1)
    lower = stats.beta.ppf(alpha, xs, n - xs + 1)
    passing = xs[lower >= p_min]
    return 0.0 if passing.size == 0 else stats.binom.sf(passing.min() - 1, n, p_true)

N_MIN, N_MAX = 20, 5000

def first_n(alpha, target=0.80, n_min=N_MIN, n_max=N_MAX):
    """Smallest N in [n_min, n_max] with power >= target, or None if there is none."""
    for n in range(n_min, n_max + 1):
        if power(n, alpha) >= target:
            return n
    return None

def sustained_n(alpha, target=0.80, n_min=N_MIN, n_max=N_MAX):
    """Smallest N such that power >= target for every N' in [N, n_max].
    Returns n_min if no N in range fails, and None if power is still below
    target at n_max (no sustained value exists within the checked range)."""
    ns = np.arange(n_min, n_max + 1)
    pw = np.array([power(int(n), alpha) for n in ns])
    failing = np.flatnonzero(pw < target)
    if failing.size == 0:
        return n_min
    if failing[-1] == ns.size - 1:
        return None
    return int(ns[failing[-1] + 1])

# defensive checks (A-036)
assert sustained_n(0.05, target=0.0) == N_MIN                       # nothing fails
assert sustained_n(0.05, target=0.80, n_max=100) is None             # never reaches 80% by N=100
assert first_n(0.05, target=0.80, n_max=100) is None

for M_family in (1, 10, 24, 48, 50, 96, 100, 400):   # Bonferroni over M_family claims, family-wise 0.05
    a = 0.05 / M_family
    print(f"M_family={M_family:4d}  first={first_n(a)}  sustained={sustained_n(a)}")
# expected sustained: 1:203 10:365 24:422 48:474 50:475 96:515 100:528 400:621
# (identical with n_max=1500)

# --- P-2.6 / A-086: N so that the whole family passes, not each claim ---
for M_family, strata in ((24, 4), (48, 4), (96, 8)):
    n = sustained_n(0.05, target=0.80 ** (1 / M_family), n_max=1500)
    old = sustained_n(0.05 / M_family, n_max=1500)
    print(f"M_family={M_family}: old N {old}, family passes {power(old, 0.05 / M_family) ** M_family:.1e} if independent;"
          f" new N {n} (no correction), {n * strata} fits")
# expected: old 422/474/515; new 459/504/560; fits 1836/2016/4480

# --- P-5.3 / A-086: does an exactly correct conformal method pass the sealed test? ---
def sealed_pass(n_c, n_s, p_req, alpha=0.10):
    k = math.ceil((n_c + 1) * (1 - alpha))
    xs = np.arange(1, n_s + 1); ok = xs[stats.beta.ppf(0.05, xs, n_s - xs + 1) >= p_req]
    if ok.size == 0:
        return 0.0
    c = np.linspace(0, 1, 20001)[1:-1]                                   # coverage given the calibration draw
    return float(np.trapezoid(stats.beta.pdf(c, k, n_c + 1 - k) * stats.binom.sf(ok.min() - 1, n_s, c), c))
print("all-pass rule, n_C = 9:", [round(9 / (9 + n), 2) for n in (9, 14, 29)])
for p_req, n_c in ((0.6, 9), (0.6, 19), (0.7, 9), (0.7, 19), (0.8, 9)):
    print(f"p_req {p_req}, n_C {n_c}:", " ".join(f"{sealed_pass(n_c, n_s, p_req):.2f}" for n_s in (10, 15, 20, 30, 40)))
# expected: 0.5 0.39 0.24; 0.6/9: 0.74 0.77 0.80 0.90 0.92; 0.7/19: ... 0.81 at n_S = 40

# --- 2d: synthetic-fit cost of candidate T2 families ---
for label, M_family, strata in (("6x2x8", 96, 8), ("6x2x4", 48, 4), ("3x2x4", 24, 4)):
    n = sustained_n(0.05 / M_family)
    print(f"{label}: {n} per stratum, {n * strata} fits")   # 4120, 1896, 1688

# --- 5c: sign-flip resolution floor, overall and per region under Option B ---
for R in (1, 2, 4, 8):
    G = 1
    while 2 / 2**G > 0.05 / R:
        G += 1
    print(f"R={R}: G >= {G}")                 # expected 6, 7, 8, 9

# --- 5e: split conformal with n_C calibration sessions ---
for n_c, alpha in ((4, 0.20), (9, 0.10), (19, 0.05)):
    k = math.ceil((n_c + 1) * (1 - alpha))
    print(f"n_C={n_c}: finest level {1 - 1/(n_c + 1):.3f}; at 1-alpha={1 - alpha:.2f} "
          f"use the {k}-th smallest score; coverage = {k/(n_c + 1):.3f} exactly without ties (>= with ties)")

# --- 5e / P-5.3: sealed sessions needed for a session-level coverage claim ---
for n in (5, 10, 15, 20, 29):
    print(f"n_S={n} all passing: 95% lower bound {0.05 ** (1 / n):.3f}")   # .549 .741 .819 .861 .902
for p_req in (0.7, 0.8, 0.9):
    print(f"lower bound >= {p_req}: {math.ceil(math.log(0.05) / math.log(p_req))} sessions")  # 9, 14, 29

# --- §0 / P-0.2: nearest-rank order statistics, with the input contract (A-040) ---
import numbers
from fractions import Fraction

_LEVEL_GRID = 1000                    # a float q stands for a level with at most three decimals (A-092)
_LEVEL_SNAP = Fraction(1, 10**12)     # ...and must lie within 1e-12 of it

def _exact_value(x):
    """x as an exact Fraction, so ints of any size and floats of any precision compare exactly (A-092).
    Raises ValueError for a non-finite value."""
    if isinstance(x, numbers.Integral):
        return Fraction(int(x))
    if isinstance(x, numbers.Rational):
        return Fraction(int(x.numerator), int(x.denominator))
    try:                                            # every Python and NumPy float type, longdouble included,
        n, d = x.as_integer_ratio()                 # gives its exact value without rounding to 64 bits
    except (ValueError, OverflowError):
        raise ValueError(f"non-finite value: {x!r}") from None
    except AttributeError:                          # another Real type: its float value, if finite
        f = float(x)
        if not math.isfinite(f):
            raise ValueError(f"non-finite value: {x!r}") from None
        n, d = f.as_integer_ratio()
    return Fraction(int(n), int(d))

def _exact_level(q):
    """q as an exact Fraction in [0, 1] (A-092)."""
    if isinstance(q, bool) or not isinstance(q, numbers.Real):
        raise TypeError("q must be a real number")
    if isinstance(q, numbers.Integral):
        level = Fraction(int(q))
    elif isinstance(q, numbers.Rational):
        level = Fraction(int(q.numerator), int(q.denominator))
    else:
        x = float(q)
        if not math.isfinite(x):
            raise ValueError("q must be finite")
        level = Fraction(round(x * _LEVEL_GRID), _LEVEL_GRID)
        if abs(Fraction(x) - level) > _LEVEL_SNAP:
            raise ValueError("a float q must be a level with at most three decimals; "
                             "pass a fractions.Fraction for any other level")
    if not 0 <= level <= 1:
        raise ValueError("q must satisfy 0 <= q <= 1")
    return level

def nearest_rank(values, q):
    """The q-quantile as the ceil(q*n)-th smallest value (k >= 1); no interpolation.
    The rank is computed in exact rational arithmetic (A-092).
    Raises ValueError for empty input, q outside [0, 1], a float q that isn't a three-decimal level,
    or non-finite values; TypeError for non-numeric values (bools and strings included)."""
    level = _exact_level(q)
    v = list(values)
    if not v:
        raise ValueError("empty input")
    for x in v:
        if isinstance(x, bool) or not isinstance(x, numbers.Real):
            raise TypeError(f"non-numeric value: {x!r}")
    keyed = sorted(((_exact_value(x), i) for i, x in enumerate(v)))   # exact order; ValueError if non-finite
    k = max(1, math.ceil(level * len(v)))
    return v[keyed[k - 1][1]]

assert nearest_rank(range(1, 38), 0.90) == 34      # 37 windows -> 34th smallest
assert nearest_rank([5], 0.90) == 5
assert nearest_rank(range(1, 11), 0.90) == 9       # q*n exactly 9 -> 9th smallest
assert nearest_rank(range(1, 11), 0.50) == 5       # median of 10 -> 5th smallest
assert nearest_rank([1, 1, 3, 4], 0.50) == 1       # ties
assert nearest_rank([3, 1, 2], 0.0) == 1 and nearest_rank([3, 1, 2], 1.0) == 3
assert nearest_rank(np.array([2.0, 7.0, 4.0]), 0.5) == 4.0   # NumPy scalars accepted
assert nearest_rank(range(1, 21), 1 - 0.95) == 1   # q*n = 1 exactly; plain float arithmetic gives 2 (A-092)
assert nearest_rank(range(1, 101), 0.07) == 7      # 0.07*100 is 7.000000000000001 in floating point
assert nearest_rank(range(1, 21), Fraction(1, 20)) == 1 and nearest_rank([10**400, 1], 1) == 10**400
for mixed in ([np.float64(1), 10**400], [10**400, np.float64(1)]):
    assert nearest_rank(mixed, 1) == 10**400        # NumPy floats mixed with huge ints: no OverflowError
for mixed in ([np.float64(2**53), 2**53 + 1], [2**53 + 1, np.float64(2**53)]):
    # compare exact values: == between a NumPy float and an int rounds the int, and can't see the error
    assert _exact_value(nearest_rank(mixed, 1)) == 2**53 + 1    # exact order whatever the input order
    assert _exact_value(nearest_rank(mixed, 0)) == 2**53

class _Wide(float):                                 # stands in for np.longdouble wider than 64 bits (x86 Linux)
    def __new__(cls, value):
        obj = super().__new__(cls, float(value))
        obj.exact = Fraction(value)
        return obj
    def as_integer_ratio(self):
        return self.exact.numerator, self.exact.denominator
a, b = _Wide(Fraction(1, 3)), _Wide(Fraction(1, 3) + Fraction(1, 10**30))   # equal once rounded to 64 bits
for pair in ([a, b], [b, a]):
    assert nearest_rank(pair, 1) is b and nearest_rank(pair, 0) is a           # exact order, either input order
for bad_values, bad_q, err in (([], 0.5, ValueError), ([1, 2], 1.5, ValueError),
                               ([1, 2], -0.1, ValueError), ([1, float("nan")], 0.5, ValueError),
                               ([1, float("inf")], 0.5, ValueError), ([1, True], 0.5, TypeError),
                               ([1, "2"], 0.5, TypeError), ([1, 2], "0.5", TypeError),
                               ([1, 2], 0.0505, ValueError), ([1, 2], float("nan"), ValueError),
                               ([1, 2], Fraction(3, 2), ValueError)):
    try:
        nearest_rank(bad_values, bad_q)
    except err:
        pass
    else:
        raise AssertionError(f"nearest_rank({bad_values!r}, {bad_q!r}) should raise {err.__name__}")

# --- P-2.12: Monte Carlo acceptance rules (A-038, A-050) ---
def cp_upper(x, n, a=0.05):
    return 1.0 if x == n else stats.beta.ppf(1 - a, x + 1, n - x)
def cp_lower(x, n, a=0.05):
    return 0.0 if x == 0 else stats.beta.ppf(a, x, n - x + 1)
def upper_rule_pass(n, U, rate):
    """P(one-sided 95% CP upper bound <= U) when the true rate is `rate`."""
    x_max = max(x for x in range(n + 1) if cp_upper(x, n) <= U)
    return stats.binom.cdf(x_max, n, rate)
def lower_rule_pass(n, L, rate):
    """P(one-sided 95% CP lower bound >= L) when the true rate is `rate`."""
    x_min = min(x for x in range(n + 1) if cp_lower(x, n) >= L)
    return stats.binom.sf(x_min - 1, n, rate)

for n, U in ((3000, 0.065), (1500, 0.070), (1000, 0.075)):      # the preregistered size table
    print(f"N={n}: false flags (upper <= {U}) P(pass) {upper_rule_pass(n, U, 0.05):.3f} at 0.05,"
          f" {upper_rule_pass(n, U, 0.08):.3f} at 0.08; power from the same S2 (lower >= 0.80)"
          f" {lower_rule_pass(n, 0.80, 0.85):.3f} at 0.85, {lower_rule_pass(n, 0.80, 0.80):.3f} at 0.80")
print(f"power at N=3000, true 0.82: {lower_rule_pass(3000, 0.80, 0.82):.3f}")
# expected: 3000: 0.968 0.000 1.000 0.047 | 1500: 0.942 0.001 1.000 0.049 | 1000: 0.949 0.013 0.993 0.043 | 0.868
for rate in (0.95, 0.90):                                       # S3 routing: lower >= 0.90 on 300 datasets
    print(f"routing, true {rate}: P(pass) = {lower_rule_pass(300, 0.90, rate):.3f}")
# expected: 0.95 -> 0.951 ; 0.90 -> 0.046

# --- 2c / A-050, A-051: Besag-Clifford sequential p-values (h = 10, B_max = 2,000) ---
h_bc, B_bc = 10, 2000
k_bc = np.arange(B_bc)
def bc_mean_draws(p):
    """E[min(T, B_max)], T = permutations until h exceedances, each exceeding w.p. p."""
    return stats.binom.cdf(h_bc - 1, k_bc, p).sum()
grid = (np.arange(2000) + 0.5) / 2000                            # p ~ Uniform(0, 1) under an exact null
mean_null = float(np.mean([bc_mean_draws(p) for p in grid]))
print(f"mean permutations per null channel per fold: {mean_null:.1f} (B_max: {B_bc})")
assert 60 < mean_null < 65
# expected: ~62.5

# --- 2c / A-051: the 2*mean fold merge keeps the smallest Holm step reachable ---
K_cf, m_ch = 5, 6
holm_min = 0.05 / (2 * m_ch)                                     # 12 hypotheses: two checks x six channels
floor_fold = 1 / (B_bc + 1)
assert 2 * floor_fold < holm_min                                 # all folds at their floor: reachable
slack = K_cf * holm_min / 2 - (K_cf - 1) * floor_fold            # one fold may sit this high
print(f"smallest Holm step {holm_min:.5f}; merged floor {2 * floor_fold:.5f}; one fold may reach {slack:.4f}")
assert 2 * (1 / 1001) < holm_min and K_cf * holm_min / 2 - (K_cf - 1) / 1001 < 0.0075   # B_max = 1,000 had little room
# expected: 0.00417; 0.00100; 0.0084

# --- P-2.12 / A-050, A-057: workload, expected versus worst case ---
null_ch = mean_null + 1
per_exact_S1 = K_cf * m_ch * null_ch
per_exact_S2 = K_cf * ((m_ch // 2) * null_ch + (m_ch // 2) * (B_bc + 1))
per_worst = K_cf * m_ch * (B_bc + 1)
planning = 1500 * per_exact_S1 + 1500 * per_exact_S2 + (1500 + 1500 + 300 + 100 + 2000) * per_worst
worst = (6400 + 2000) * per_worst
print(f"refits per dataset run: S1 exact {per_exact_S1:,.0f}, S2 exact {per_exact_S2:,.0f}, worst {per_worst:,}")
print(f"total refits: planning {planning / 1e6:,.0f} M, worst {worst / 1e6:,.0f} M")
for label, n in (("planning", planning), ("worst", worst)):
    vh = n * 0.010 / 3600
    print(f"ridge at 10 ms, {label}: {vh:,.0f} vCPU-h, ~${vh * 0.04:,.0f}")
calibrations = K_cf * 6400
for c_fit_min in (3, 30):
    vcpu_h = calibrations * c_fit_min / 60
    print(f"calibrations ({calibrations}) at {c_fit_min} vCPU-min: {vcpu_h:,.0f} vCPU-h, ~${vcpu_h * 0.04:,.0f}")
# expected: 1,905 / 30,967 / 60,030; 373 M / 504 M; 1,037 vCPU-h ~$41 / 1,401 ~$56; 1,600 ~$64 / 16,000 ~$640

# --- §2c / A-055, A-062, A-068, A-069: W from every resource, over the VM lifetime (illustrative prices) ---
def worst_case_W(task_count, parallelism, wall_clock_h, l_watch_h, vm_price_h, disk_gb, disk_price_gb_month,
                 log_gib, log_price_gib, out_gb, retention_months, storage_price_gb_month,
                 class_a_ops=0, class_b_ops=0, a_price_1000=0.005, b_price_1000=0.0004, egress_price_gb=0.0):
    n_vm = min(task_count, parallelism)                          # one task per VM, no packing assumed (A-062)
    t_life = wall_clock_h + l_watch_h
    vm = n_vm * t_life * vm_price_h
    disk = n_vm * t_life * disk_gb * disk_price_gb_month / 730
    ops = class_a_ops / 1000 * a_price_1000 + class_b_ops / 1000 * b_price_1000                    # A-068
    export = out_gb * egress_price_gb                            # one download to the archive drive (A-069)
    return vm + disk + log_gib * log_price_gib + out_gb * retention_months * storage_price_gb_month + ops + export
W_args = dict(task_count=1000, parallelism=10, wall_clock_h=16.5, l_watch_h=0.5, vm_price_h=0.20,
                 disk_gb=50, disk_price_gb_month=0.04, log_gib=1, log_price_gib=0.50,
                 out_gb=10, retention_months=12, storage_price_gb_month=0.02)
W = worst_case_W(**W_args)
W_full = worst_case_W(**W_args, class_a_ops=112_000, class_b_ops=120_000, egress_price_gb=0.12)
print(f"W: 10 VMs x (16.5 h + 0.5 h) + disks + 1 GiB logs + 10 GB kept 12 months: ${W:.2f}")
assert abs(W - 37.37) < 0.01
print(f"W with storage requests and the archive export: ${W_full:.2f}")
assert abs(W_full - 39.17) < 0.01
n_vm_quota = 32 // 4                                             # 32-vCPU quota, 4-vCPU machine type
r_max = n_vm_quota * (0.20 + 50 * 0.04 / 730)                    # whole machine plus boot disk (A-062)
for hours, label in ((24, "24 h response"), (14 * 24, "14 days, Batch's own limit")):
    print(f"spend-rate cap {r_max:.2f} $/h; exposure over {label}: ${r_max * hours:,.0f}")
# expected: $37.37; $39.17; 1.62 $/h; $39; $545

# --- P-2.14 / A-064, A-086: demonstrating at least 95% coverage (600 datasets, lower bound >= 0.95) ---
for true_cov in (0.99, 0.98, 0.95):
    print(f"coverage >= 0.95 shown, true {true_cov}: P(pass) = {lower_rule_pass(600, 0.95, true_cov):.3f}")
x_need = min(x for x in range(601) if cp_lower(x, 600) >= 0.95)
print(f"needed: {x_need} of 600; nominal level of the 198th of 199: {198 / 200}")
assert x_need == 580
print(f"all 8 tests pass at true 0.98: 600 datasets {lower_rule_pass(600, 0.95, 0.98) ** 8:.2f}, 500 datasets {lower_rule_pass(500, 0.95, 0.98) ** 8:.2f}")
# expected: 1.000, 0.989, 0.032; 580; 0.99; 0.92, 0.81

# --- 2c / A-065: bounding the average parameter error does not bound the error in one dataset ---
def param_bounds(prior_sd, truth_sds, reps=1000, dims=6, m=400, B=199, seed=1):
    """Linear model with a Gaussian prior. Coverage of the realised error e by v8.1's bound, Q_boot, and E."""
    rng = np.random.default_rng(seed); scale = np.logspace(0, -1.2, dims)
    X = rng.standard_normal((m, dims)) * scale; Xh = rng.standard_normal((m, dims)) * scale
    G = Xh.T @ Xh / m; h = 1 / prior_sd ** 2; Ai = np.linalg.inv(X.T @ X + h * np.eye(dims))
    M = h * Ai @ G @ Ai
    q_prior = stats.chi2.ppf(0.95, dims) * np.linalg.eigvalsh((M + M.T) / 2)[-1]
    hits = np.zeros(3)
    for _ in range(reps):
        d = rng.standard_normal(dims); truth = d / np.linalg.norm(d) * truth_sds * prior_sd
        y = X @ truth + rng.standard_normal(m); fit = Ai @ (X.T @ y)
        sd = math.sqrt(((y - X @ fit) ** 2).sum() / (m - dims))
        dev = (X @ fit + sd * rng.standard_normal((B, m))) @ X @ Ai - fit
        e_b = np.einsum("bi,ij,bj->b", dev, G, dev)
        e = (fit - truth) @ G @ (fit - truth)
        mean_bound = np.sort(rng.choice(e_b, (400, B)).mean(axis=1))[379]     # v8.1: 95% bound on the average
        q = np.sort(e_b)[197]                                                 # the 198th smallest
        hits += [e <= mean_bound, e <= q, e <= (math.sqrt(q) + math.sqrt(q_prior)) ** 2]
    return hits / reps
# expected (simulated, seed 1): 0.62/0.990/0.990, 0.60/0.989/1.000, 0.43/0.963/1.000
for prior_sd, truth_sds in ((100.0, 0.0), (0.3, 2.0), (0.1, 3.0)):
    c = param_bounds(prior_sd, truth_sds)
    print(f"prior sd {prior_sd}, truth {truth_sds} sd away: covered by v8.1 {c[0]:.2f}, Q_boot {c[1]:.3f}, E {c[2]:.3f}")
    assert c[0] < 0.75 and c[2] > 0.95
print(f"10 directions: 99% bound / average = {stats.chi2.ppf(0.99, 10) / 10:.2f};"
      f" rho with 2,500 samples = {stats.chi2.ppf(0.99, 10) / 2500:.4f}")

# --- 2c / A-073, A-074: one bound for all channels, and a prior that is wrong ---
for dims in (6, 20):
    print(f"{dims} parameters: the prior's 95% region reaches {math.sqrt(stats.chi2.ppf(0.95, dims)):.2f} prior sd")
def joint_bounds(prior_sd, radius, reps=1000, C=6, dims=6, m=400, cells=8, B=199, seed=1):
    """Six channels sharing six parameters; truth at `radius` prior sd. Joint coverage and conflict rates."""
    rng = np.random.default_rng(seed); scale = np.logspace(0, -1.2, dims); w = m // cells
    X = np.vstack([rng.standard_normal((m, dims)) * scale for _ in range(C)])
    Xh = [rng.standard_normal((m, dims)) * scale * np.repeat(np.linspace(0.4, 1.8, cells), w)[:, None] for _ in range(C)]
    G = np.array([h.T @ h / m for h in Xh])                                               # per channel
    Gc = np.array([h[k * w:(k + 1) * w].T @ h[k * w:(k + 1) * w] / w for h in Xh for k in range(cells)])  # per channel and cell
    A = X.T @ X; hh = 1 / prior_sd ** 2; Ai = np.linalg.inv(A + hh * np.eye(dims)); L = np.linalg.cholesky(A)
    P = hh * Ai; chi = stats.chi2.ppf(0.95, dims) * prior_sd ** 2
    q_prior = lambda GG: np.array([chi * np.linalg.eigvalsh(P @ g @ P)[-1] for g in GG])
    scale_of = lambda GG: np.array([np.trace(Ai @ g) for g in GG])
    S = np.linalg.inv(prior_sd ** 2 * np.eye(dims) + np.linalg.inv(A))
    n = len(X); hits = np.zeros(6)
    for _ in range(reps):
        d = rng.standard_normal(dims); truth = d / np.linalg.norm(d) * radius * prior_sd
        y = X @ truth + rng.standard_normal(n); fit = Ai @ (X.T @ y)
        sd = math.sqrt(((y - X @ fit) ** 2).sum() / (n - dims))
        dev = (A @ fit + (sd * rng.standard_normal((B, dims))) @ L.T) @ Ai - fit          # bootstrap refits
        def bound(GG):
            e_b = np.einsum("bi,cij,bj->bc", dev, GG, dev); sc = scale_of(GG)
            q = np.sort((e_b / sc).max(axis=1))[197] * sc                                 # simultaneous: largest scaled error
            widen = float((q / np.sort(e_b, axis=0)[197]).mean())                          # vs separate 99% bounds
            return q, (np.sqrt(q) + np.sqrt(q_prior(GG))) ** 2, np.einsum("i,cij,j->c", fit - truth, GG, fit - truth), widen
        q, E, e, widen = bound(G); _, E_cell, e_cell, _ = bound(Gc)
        ls = np.linalg.solve(A, X.T @ y); conflict = ls @ S @ ls > stats.chi2.ppf(0.99, dims)
        ok = bool((e <= E).all())
        hits += [bool((e <= q).all()), ok, bool((e_cell <= E_cell).all()), conflict, ok or conflict, widen]
    return hits / reps
for prior_sd, radius in ((100.0, 0.0), (0.1, 3.0), (0.1, 5.0), (0.03, 5.0), (0.03, 10.0)):
    r = joint_bounds(prior_sd, radius)
    print(f"prior sd {prior_sd}, truth {radius} sd: all channels, bootstrap only {r[0]:.3f}, with prior term {r[1]:.3f},"
          f" all cells {r[2]:.3f}; conflict raised {r[3]:.3f}; covered or flagged {r[4]:.3f}")
    assert r[4] >= 0.95
    print(f"  simultaneous bound / separate bounds: {r[5]:.2f}x")
# expected: 3.55, 5.60; joint with prior term 0.989 / 1.000 / 1.000 / 1.000 / 0.932; covered or flagged >= 0.978; widening about 1.1x
print(f"six separate 99% bounds hold together at least {1 - 6 * 0.01:.2f} of the time;"
      f" one separate direction each: bounds {stats.chi2.ppf(1 - 0.01 / 6, 1) / stats.chi2.ppf(0.99, 1):.2f}x wider")
print(f"four bounds quoted together, 580 of 600 at 98.75%: {cp_lower(580, 600, 0.0125):.3f}")
# expected: 0.94, 1.49; 0.946

# --- §2e / A-077: what a clean sweep over V vehicles shows ---
print("vehicles, all passing:", ", ".join(f"{V}: {0.05 ** (1 / V):.2f}" for V in (3, 5, 8, 10, 14)))
# expected: 0.37, 0.55, 0.69, 0.74, 0.81

# --- §2e / A-080: counting sources instead of vehicles ---
def count_units(rows):
    """rows: (source, vehicle, configuration, design, passed). Returns k, V, k_d, D; each vehicle and design counts once."""
    by_v, by_d = {}, {}
    for _, vehicle, _, design, passed in rows:
        by_v[vehicle] = by_v.get(vehicle, True) and passed; by_d[design] = by_d.get(design, True) and passed
    return sum(by_v.values()), len(by_v), sum(by_d.values()), len(by_d)
five = [("s1", "A", "a1", "survey", True), ("s2", "A", "a1", "survey", True), ("s3", "A", "a2", "survey", True),
        ("s4", "B", "b1", "survey", True), ("s5", "B", "b1", "survey", True)]
assert count_units(five) == (2, 2, 1, 1)
assert count_units(five + [("s6", "B", "b2", "survey", False)]) == (1, 2, 0, 1)            # one failing configuration fails the vehicle
wrong, right = 0.05 ** (1 / 5), 0.05 ** (1 / 2)
print(f"five sources, two vehicles, all passing: counted as five {wrong:.2f}, correctly {right:.2f};"
      f" chance of earning the wrong claim when it is just false: {wrong ** 2:.2f}")
print("best case, wave 1: V=3, D=2:", f"{0.05 ** (1 / 3):.2f}, {0.05 ** (1 / 2):.2f};", "waves 1 and 2: V=7, D=5:", f"{0.05 ** (1 / 7):.2f}, {0.05 ** (1 / 5):.2f}")
print(f"possible duplicate, both failed: kept apart {cp_lower(3, 5):.2f}, merged {cp_lower(3, 4):.2f}; report the lower")
# expected: 0.55, 0.22, 0.30; 0.37, 0.22; 0.65, 0.55; 0.19, 0.25

# --- 2c / A-066: screens versus equivalence tests ---
def r2_of_cv(c):                                                 # R^2 of u^2 on the features, Gaussian u, variance spread c
    return c * c / (2 + 3 * c * c)
def ncf_lam(n, c):
    return n * r2_of_cv(c) / (1 - r2_of_cv(c))
q_b = 20
for n in (300, 1000):
    miss = stats.ncf.cdf(stats.f.ppf(0.99, q_b, n - q_b - 1), q_b, n - q_b - 1, ncf_lam(n, 0.20))
    print(f"v8.1 screen misses a 20% variance spread at n={n}: {miss:.2f}")
for n in (1500, 2000, 2500):
    se = 1 / math.sqrt(n); lim = 0.10 - 1.645 * se
    e12 = (2 * stats.norm.cdf(lim / se) - 1) ** 40               # 20 lags of u and 20 of u^2, all must pass
    e3 = stats.f.cdf(stats.ncf.ppf(0.05, q_b, n - q_b - 1, ncf_lam(n, 0.25)), q_b, n - q_b - 1)
    print(f"equivalence at n={n}: P(E1 and E2 pass) {e12:.2f}, P(E3 passes) {e3:.2f}")
print(f"30 junctions can only rule out correlations above {1.645 / math.sqrt(30):.2f}")
# expected: 0.93, 0.48; 0.35/0.83/0.97 and ~1.00; 0.30

# --- §2d / A-069: one drive versus two (illustrative 2% annual failure rate, 30-day replacement) ---
afr = 0.02
print(f"3 years: one drive fails {1 - (1 - afr) ** 3:.3f}; both of two within 30 days {3 * 2 * afr ** 2 * 30 / 365:.5f}")
# expected: 0.059; 0.00020

# --- 2c / A-054, A-059: the three-cornered hat, and why it needs a fourth sensor ---
def hat3(v_ab, v_ac, v_bc):
    return (0.5 * (v_ab + v_ac - v_bc), 0.5 * (v_ab + v_bc - v_ac), 0.5 * (v_ac + v_bc - v_ab))
sig2 = np.array([0.3, 0.5, 0.7, 0.6]) ** 2                       # true variances of sensors a, b, c, d
def pair_vars(cov_ab):
    """Pairwise difference variances when only a and b are correlated."""
    V = np.diag(sig2).astype(float); V[0, 1] = V[1, 0] = cov_ab
    return {(i, j): V[i, i] + V[j, j] - 2 * V[i, j] for i in range(4) for j in range(i + 1, 4)}
ind, cor = pair_vars(0.0), pair_vars(0.05)
assert np.allclose(hat3(ind[0, 1], ind[0, 2], ind[1, 2]), sig2[:3])                  # independent: exact
wrong = hat3(cor[0, 1], cor[0, 2], cor[1, 2])
assert min(wrong) > 0 and not np.allclose(wrong, sig2[:3])       # correlated: all positive, all wrong
print("three sensors, correlated a and b:", [round(x, 3) for x in wrong], "true", [round(x, 3) for x in sig2[:3]])
pairs = sorted(ind)
A4 = np.array([[1.0 if k in ij else 0.0 for k in range(4)] for ij in pairs])         # 6 equations, 4 unknowns
def misfit(pv):
    y = np.array([pv[ij] for ij in pairs]); x, *_ = np.linalg.lstsq(A4, y, rcond=None)
    return float(np.linalg.norm(A4 @ x - y))
assert np.linalg.matrix_rank(A4) == 4 and misfit(ind) < 1e-12 and misfit(cor) > 0.01  # the fourth sensor detects it
print(f"four sensors: misfit independent {misfit(ind):.1e}, correlated {misfit(cor):.3f}")
shared = 0.02                                                    # equal covariance between every pair
com = {ij: ind[ij] - 2 * shared for ij in pairs}
est, *_ = np.linalg.lstsq(A4, np.array([com[ij] for ij in pairs]), rcond=None)
assert misfit(com) < 1e-12 and np.allclose(est, sig2 - shared)   # shared noise: undetectable, estimates too small
print("four sensors, shared noise: misfit", f"{misfit(com):.1e};", "every variance too small by", shared)

# --- 5e / A-046: what the within-session requirement implies for scheduled windows ---
assert math.ceil(0.90 * 80) == 72                                # 80 valid of 100 scheduled: 72 must pass
for f_valid in (1.0, 0.9, 0.8):
    print(f"valid fraction {f_valid}: at least {0.9 * f_valid:.2f} of scheduled windows known to pass")
# expected: 0.90, 0.81, 0.72

# --- 6D: seeds per arm, paired, 80% power, two-sided 5%; conservative s from a 5-seed pilot ---
z = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)
inflate = math.sqrt(4 / stats.chi2.ppf(0.20, 4))        # ~1.558
for delta in (15, 10, 5):
    print(delta, round((z * 15 / delta) ** 2), round((z * 15 * inflate / delta) ** 2))
# expected: 15: 8 / 19   10: 18 / 43   5: 71 / 171

# --- 6A: the single-objective QP counterexample (B=1, tau=1, W=lambda=1, 0<=u<=2) ---
u = np.linspace(0, 2, 200001)
print("argmin", u[np.argmin((u - 1) ** 2 + u ** 2)])    # 0.5: delivers half the request
