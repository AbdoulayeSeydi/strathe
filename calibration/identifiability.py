"""
Per-parameter identifiability of a calibration (PROJECT_STATUS.md #100): how much the data sees each value, how
uncertain it is, and a plain label, from the Jacobian of the fit's own residuals at the calibrated point
(automated_identifiability_report.identifiability_for_result computes it; this module only does the statistics).

## Uncertainty: a sandwich over 10 s blocks, because residuals are correlated in time
The residuals of a replayed recording aren't independent: a model error at one moment persists for the next few
seconds. Treating them as independent (the usual s^2 (J'J)^-1) gives intervals of the wrong width. So the covariance
is the cluster-robust sandwich (Liang and Zeger 1986)

    Cov = (J'J)^-1  [ sum over blocks b of  J_b' e_b e_b' J_b ]  (J'J)^-1  x  G/(G-1) (n-1)/(n-p)

with the residual rows cut into contiguous blocks of BLOCK_S seconds within each recording (rows are time samples,
6 axes each, in time order): residuals within a block may be correlated in any way; across blocks they're taken as
independent. G is the number of blocks, n the rows, p the parameters (the CR1 small-sample factor).

How it was chosen (#100 Part 0, on known truth with DVL and gyro noise, 14 converged fits, 112 estimates): the truth
fell inside the 95% interval 99% of the time with independent residuals (too wide), 91% with one block per
recording (too few blocks), 95.5% [90, 99] with 1 s and 10 s blocks, 94.6% with 60 s. 10 s is the middle choice.
tests/test_identifiability.py checks the correction on data with AR(1) errors of known correlation.

## Measured priors
A prior (value v, standard deviation sigma) enters the fit as the residual s (theta - v) / sigma
(optimizer.gaussian_prior_wrapper), so the estimate solves the penalised problem and its covariance is
    Cov = H^-1 [ data meat + diag(s^4 / sigma^2) ] H^-1,   H = J'J + diag(s^2 / sigma^2)
(the second meat term is the measurement's own error). The weight s is the data's effective noise *for that value*
(prior_scales): the ratio of its sandwich standard error to the one J'J alone gives, so one prior is weighed as 1/se^2
against 1/sigma^2. Before 23 Nov 2026 s was one number (residual RMS x lag-1 AR(1) inflation), which on known truth
under-weighed a prior by up to 40x, and the covariance left the prior out.

## Labels
- `at a limit`: the fit ended within 1% of a bound; no interval is given (one there means little).
- `held by a prior`: the fit used a measured value (`priors:`), and the data alone (`se_data`) would have
  known it less well than the prior does.
- `not seen`: its sensitivity (the Jacobian's column norm, scaled by the parameter's range, as a share of the
  largest) is under NOT_SEEN_SENSITIVITY: the data barely moves with it.
- `weak`: it's a leading member of a combination the data barely constrains (WEAK_COMBINATION_RATIO, the existing
  identifiability check) or correlates with another parameter at |r| >= WEAK_CORRELATION.
- `identified`: otherwise. Its 95% interval is the fitted value +- 1.96 sandwich standard errors.
A fit that didn't converge gets labels but no intervals: the intervals describe a converged fit's noise, not an
optimiser that stopped early (#100 Part 0: one of 15 known-truth fits).
"""
from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

BLOCK_S = 10.0
Z95 = 1.96
LIMIT_FRACTION = 0.01
WEAK_CORRELATION = 0.9
# Tuned on the calibration partition before any proof row (#100 Part 1; m0/tune): interior truth seed 0, 4 recordings,
# fitted turning, with no yaw torque, and sideways still (v, p, r exactly 0). In the moving fits the poorly recovered
# values (Ieff_roll, Ieff_pitch: 2.1e-4 to 8.6e-4, 0.05-9% of range off) sat below the smallest sensitivity recovered
# within 1% of range (net_buoyancy_z, 2.2e-3); the floor is their geometric midpoint. In the sideways-still fit every
# one of the 9 sway, roll and yaw values ended at a limit or weak.
NOT_SEEN_SENSITIVITY = 1.4e-3
WEAK_COMBINATION_RATIO = 1e-3   # as automated_identifiability_report (a near-null direction)


def block_sandwich_cov(J: np.ndarray, e: np.ndarray, run_rows: Sequence[int], rows_per_block: int,
                       prior_sigma: np.ndarray = None, prior_scale: np.ndarray = None) -> tuple:
    """(covariance, blocks used). prior_sigma, prior_scale (per parameter; sigma inf: no prior): the penalised fit's
    covariance (see Measured priors above). J, e: the stacked Jacobian and residuals; run_rows: how many residual entries each
    recording contributes, in order; rows_per_block: entries per block (block seconds x sample rate x 6 axes)."""
    J = np.asarray(J, dtype=float)
    e = np.asarray(e, dtype=float)
    n, p = J.shape
    bread = np.linalg.pinv(J.T @ J)
    meat = np.zeros((p, p))
    G = 0
    start = 0
    for m in run_rows:
        for k in range(start, start + m, rows_per_block):
            stop = min(k + rows_per_block, start + m)
            g = J[k:stop].T @ e[k:stop]
            meat += np.outer(g, g)
            G += 1
        start += m
    if start != n:
        raise ValueError(f"the recordings' residual counts add up to {start}, not {n}")
    c = (G / max(G - 1, 1)) * ((n - 1) / max(n - p, 1))
    if prior_sigma is None or not np.isfinite(prior_sigma).any():
        return bread @ meat @ bread * c, G
    w = np.asarray(prior_scale, dtype=float) ** 2 / np.asarray(prior_sigma, dtype=float) ** 2    # 0 where sigma is inf
    H = J.T @ J + np.diag(w)
    d = 1.0 / np.sqrt(np.where(np.diag(H) > 0, np.diag(H), 1.0))   # unit diagonal: a tight prior can't swamp the rest
    bread = np.linalg.pinv(H * np.outer(d, d)) * np.outer(d, d)
    return bread @ (meat * c + np.diag(w * np.asarray(prior_scale, dtype=float) ** 2)) @ bread, G


def prior_scales(J: np.ndarray, e: np.ndarray, run_rows: Sequence[int], rate_hz: float) -> np.ndarray:
    """Per parameter, the data's effective noise for weighing a measured value against it: its block-sandwich standard
    error over the one J'J alone gives."""
    J = np.asarray(J, dtype=float)
    cov, _ = block_sandwich_cov(J, e, run_rows, int(round(BLOCK_S * rate_hz)) * 6)
    unit = np.clip(np.diag(np.linalg.pinv(J.T @ J)), 0, None)
    with np.errstate(invalid="ignore", divide="ignore"):
        s = np.sqrt(np.clip(np.diag(cov), 0, None) / unit)
    return np.where(np.isfinite(s), s, 0.0)


def naive_cov(J: np.ndarray, e: np.ndarray) -> np.ndarray:
    """s^2 (J'J)^-1: residuals taken as independent (kept for comparison only)."""
    n, p = J.shape
    return np.linalg.pinv(J.T @ J) * float(e @ e) / max(n - p, 1)


def sensitivities(J: np.ndarray, widths: np.ndarray) -> np.ndarray:
    """Each parameter's effect on the residuals over its allowed range, as a share of the largest."""
    s = np.linalg.norm(J * widths, axis=0)
    return s / s.max() if s.max() > 0 else s


def correlations(cov: np.ndarray) -> np.ndarray:
    d = np.sqrt(np.clip(np.diag(cov), 0, None))
    with np.errstate(invalid="ignore", divide="ignore"):
        c = cov / np.outer(d, d)
    return np.nan_to_num(c)


def per_parameter(names: Sequence[str], x: np.ndarray, lb: np.ndarray, ub: np.ndarray, J: np.ndarray, e: np.ndarray,
                  run_rows: Sequence[int], rate_hz: float, weak_members: Sequence[str] = (), converged: bool = True,
                  priors: Optional[dict] = None, not_seen: float = None, prior_weights: Optional[dict] = None) -> dict:
    """{name: {value, label, sensitivity, se, ci95, correlated_with}} plus the method's own settings. priors: the
    measured values the fit used; prior_weights: the weight s each entered it with ({name: s}). With priors, se and ci95
    include them, and se_data is the data's alone (which decides the labels)."""
    not_seen = NOT_SEEN_SENSITIVITY if not_seen is None else not_seen
    x, lb, ub = (np.asarray(a, dtype=float) for a in (x, lb, ub))
    widths = ub - lb
    rows = int(round(BLOCK_S * rate_hz)) * 6
    matched = sum(run_rows) == np.asarray(J).shape[0] == len(e)
    if matched:
        cov, G = block_sandwich_cov(J, e, run_rows, rows)
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
    else:   # residuals that don't line up with the Jacobian's rows: labels from J alone, no intervals
        cov, G = np.linalg.pinv(np.asarray(J, dtype=float).T @ np.asarray(J, dtype=float)), 0
        se = np.full(len(names), np.nan)
        converged = False
    sens = sensitivities(J, widths)
    corr = correlations(cov)
    priors = priors or {}
    se_data = se
    if matched and priors and prior_weights:
        sig = np.array([float(priors[n]["sigma"]) if n in priors and n in prior_weights else np.inf for n in names])
        wt = np.array([float(prior_weights.get(n, 0.0)) for n in names])
        se = np.sqrt(np.clip(np.diag(block_sandwich_cov(J, e, run_rows, rows, sig, wt)[0]), 0, None))
    out = {}
    for i, n in enumerate(names):
        others = [(names[j], float(corr[i, j])) for j in range(len(names)) if j != i and abs(corr[i, j]) >= WEAK_CORRELATION]
        at_limit = min(x[i] - lb[i], ub[i] - x[i]) < LIMIT_FRACTION * widths[i]
        if at_limit:
            label = "at a limit"
        elif n in priors and se_data[i] >= float(priors[n]["sigma"]):
            label = "held by a prior"
        elif sens[i] < not_seen:
            label = "not seen"
        elif n in weak_members or others:
            label = "weak"
        else:
            label = "identified"
        row = {"value": float(x[i]), "label": label, "sensitivity": float(sens[i]), "se": float(se[i]),
               "correlated_with": sorted(others, key=lambda t: -abs(t[1]))}
        if priors:
            row["se_data"] = float(se_data[i])
        if converged and label in ("identified", "weak", "held by a prior"):
            row["ci95"] = [float(x[i] - Z95 * se[i]), float(x[i] + Z95 * se[i])]
        out[n] = row
    return {"parameters": out, "method": {"uncertainty": f"block sandwich, {BLOCK_S:g} s blocks", "blocks": G,
                                          "not_seen_sensitivity": not_seen, "weak_correlation": WEAK_CORRELATION,
                                          "converged": bool(converged),
                                          **({} if matched else {"no_intervals": "the residuals didn't line up with "
                                                                                  "the Jacobian's rows"})}}
