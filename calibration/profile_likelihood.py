#!/usr/bin/env python3
"""
Profile likelihood for chosen calibrated values (PROJECT_STATUS.md #100 Part 1; opt-in, a few hours): a check on the
straight-line approximation behind each value's 95% interval (identifiability.py).

The interval comes from the Jacobian at the calibrated point, so it assumes the cost is quadratic in each value over
the interval. The profile tests that: for a value theta with interval half-width h (1.96 x its block-sandwich
standard error), it refits every other free value with theta held at theta_hat + k h, k in -2, -1, 0, +1, +2. Each
refit starts from the calibrated point and uses the calibration's own objective (fitted_objective: the same data,
sampling, torque reference point, axis scaling, held values), loss and scaling, with a short budget (PROFILE_NFEV).
The refit at k = 0 is the reference, so every point gets the same budget: Delta(theta) = cost(theta) - cost(k = 0).

The cost isn't a log-likelihood (its loss is soft_l1 and its residuals are correlated in time), so Delta can't be
read against chi-squared directly. It's scaled so that an exactly quadratic cost gives back the sandwich interval:
    a = (Delta(+h) + Delta(-h)) / (2 h^2),  D(theta) = Delta(theta) / (a se^2),  interval {theta: D <= 1.96^2}
Each end is where sqrt(D) crosses 1.96, interpolated linearly between grid points. Each side's end is reported as a
ratio of h: 1 means the sandwich interval is right on that side, under 1 that it is too long there, over 1 too short.
A side whose D at 2h is still under 1.96^2 is "beyond" (over 2). A grid point outside the value's limits is clipped
to the limit and marked. A refit with a lower cost than the reference (Delta < 0) means the calibration wasn't at its
minimum along that value: reported as `lower_found`, with how much lower.

Only values with an interval are profiled (identified, weak, held by a prior); values at a limit or not seen have none
to check. Calibrations with priors, the drag prior or a free decay are refused: their objective has more than the
data's residuals, which the profile doesn't rebuild.

    python profile_likelihood.py --result OUT --data-dir LOGS --spec SPEC [--params Nr Kp] [--nfev 15] [--workers 2]

writes OUT/profile_report.json. Needs OUT/identifiability_report.json (`strathe calibrate` writes it).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time

import numpy as np

CANDIDATES = ("Nr", "Kp", "Mq", "cg_cb_offset_z", "net_buoyancy_z")   # the plan's: yaw, roll, pitch damping; buoyancy
GRID = (-2, -1, 0, 1, 2)
PROFILE_NFEV = 15
Z95 = 1.959963984540054


def _residuals_factory(ctx: dict, workers: int):
    from objective import ParallelJointResiduals, joint_residuals
    evaluator = ParallelJointResiduals(ctx["train_runs"], ctx["vehicle"], workers) if workers >= 2 else None
    fn = evaluator if evaluator is not None else joint_residuals

    def residuals(x_full):
        return fn(x_full, ctx["train_runs"], ctx["vehicle"], ctx["scales"], True, None, ctx["horizon"])
    return residuals, evaluator


def refit(ctx: dict, residuals, name: str, value: float, nfev: int) -> dict:
    """Every free value but `name` refitted with `name` held at `value`, from the calibrated point: the calibration's
    loss, scaling and tolerances (optimizer.CalibrationConfig's defaults)."""
    from scipy.optimize import least_squares
    from optimizer import CalibrationConfig
    cc = CalibrationConfig()
    names, free = ctx["names"], ctx["free"].copy()
    i = names.index(name)
    free[i] = False
    full = ctx["full"].copy()
    full[i] = value
    lb, ub = ctx["lb"][free], ctx["ub"][free]
    x0 = np.clip(full[free], lb, ub)

    def r(xf):
        x = full.copy()
        x[free] = xf
        return residuals(x)
    t0 = time.monotonic()
    res = least_squares(r, x0, bounds=(lb, ub), method=cc.method, loss=cc.loss, f_scale=cc.f_scale, ftol=cc.ftol,
                        xtol=cc.xtol, gtol=cc.gtol, x_scale=(ub - lb), max_nfev=nfev)
    return {"value": float(value), "cost": float(res.cost), "nfev": int(res.nfev), "status": int(res.status),
            "seconds": round(time.monotonic() - t0, 1)}


def _end(theta_hat: float, h: float, side: int, d: dict):
    """Where sqrt(D) crosses Z95 on one side (side +1 or -1), as a ratio of h; ('beyond', None) if it doesn't by 2h."""
    pts = [(0.0, 0.0)] + [(k, math.sqrt(max(d[side * k], 0.0))) for k in (1, 2) if side * k in d]
    for (k0, s0), (k1, s1) in zip(pts, pts[1:]):
        if s1 >= Z95:
            return k0 + (Z95 - s0) / (s1 - s0) * (k1 - k0) if s1 > s0 else k1
    return None


def profile_value(ctx: dict, residuals, name: str, se: float, nfev: int, log=print) -> dict:
    i = ctx["names"].index(name)
    theta, lo, hi = float(ctx["full"][i]), float(ctx["lb"][i]), float(ctx["ub"][i])
    h = Z95 * se
    points = {}
    for k in GRID:
        v = theta + k * h
        clipped = not lo <= v <= hi
        points[k] = {**refit(ctx, residuals, name, min(max(v, lo), hi), nfev), "clipped": clipped}
        log(f"  {name} k={k:+d}: value {points[k]['value']:.6g}, cost {points[k]['cost']:.8g}"
            f"{' (clipped to its limit)' if clipped else ''} ({points[k]['seconds']:.0f} s)")
    ref = points[0]["cost"]
    delta = {k: points[k]["cost"] - ref for k in GRID}
    lower = min(delta.values())
    out = {"value": theta, "se": se, "half_width": h, "points": {str(k): p for k, p in points.items()},
           "delta": {str(k): delta[k] for k in GRID}, "reference_cost": ref,
           "lower_found": lower < 0, "lower_by_share": float(-lower / ref) if lower < 0 and ref > 0 else 0.0}
    a = (delta[1] + delta[-1]) / (2 * h * h)
    if not a > 0:
        out.update(curvature=float(a), ends=None, note="no upward curvature at +-h: the cost doesn't rise, so no interval")
        return out
    d = {k: delta[k] / (a * se * se) for k in GRID if k}
    ends = {"low": _end(theta, h, -1, d), "high": _end(theta, h, +1, d)}
    out.update(curvature=float(a), deviance={str(k): v for k, v in d.items()},
               ends={s: ("beyond" if e is None else float(e)) for s, e in ends.items()},
               ci95=[theta - (2 * h if ends["low"] is None else ends["low"] * h),
                     theta + (2 * h if ends["high"] is None else ends["high"] * h)],
               ci95_open={"low": ends["low"] is None, "high": ends["high"] is None},
               clipped=[k for k in GRID if points[k]["clipped"]])
    return out


def profile(result_dir: str, data_dir: str, spec_path: str, params=None, nfev: int = PROFILE_NFEV, workers: int = 1,
            output: str = None, log=print) -> dict:
    from automated_identifiability_report import fitted_objective
    ctx = fitted_objective(result_dir, data_dir, spec_path)
    obj = ctx["metrics"].get("objective") or {}
    extra = [k for k in ("priors", "drag", "free_decay") if obj.get(k)]
    if extra:
        raise ValueError(f"profile: this calibration's objective has {', '.join(extra)}, which the profile doesn't "
                         f"rebuild; profile a calibration without them")
    rep_path = os.path.join(result_dir, "identifiability_report.json")
    if not os.path.exists(rep_path):
        raise FileNotFoundError(f"profile: {rep_path} is missing; it gives each value's interval (run "
                                f"automated_identifiability_report.py --result {result_dir} first)")
    ident = json.load(open(rep_path, encoding="utf-8"))["parameters"]
    wanted = list(params or CANDIDATES)
    unknown = [n for n in wanted if n not in ctx["names"]]
    if unknown:
        raise ValueError(f"profile: unknown value(s) {unknown}")
    residuals, evaluator = _residuals_factory(ctx, workers)
    t0 = time.monotonic()
    out, skipped = {}, {}
    try:
        for n in wanted:
            p = ident.get(n)
            if p is None:
                skipped[n] = "held: not fitted"
            elif not p.get("ci95"):
                skipped[n] = f"no interval to check ({p['label']})"
            else:
                log(f"Profiling {n} ({p['label']}, se {p['se']:.4g}):")
                out[n] = {"label": p["label"], **profile_value(ctx, residuals, n, float(p["se"]), nfev, log)}
    finally:
        if evaluator is not None:
            evaluator.close()
    report = {"parameters": out, "skipped": skipped,
              "method": {"grid_half_widths": list(GRID), "nfev": nfev, "z": Z95,
                         "scaling": "a quadratic cost gives back the block-sandwich interval"},
              "elapsed_s": round(time.monotonic() - t0, 1)}
    output = output or os.path.join(result_dir, "profile_report.json")
    with open(output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


def words(report: dict) -> list:
    """Plain lines for the report: each profiled value's two sides."""
    lines = []
    for n, p in report["parameters"].items():
        if not p.get("ends"):
            lines.append(f"{n}: {p.get('note', 'no interval')}")
            continue
        side = lambda e: "beyond 2x" if e == "beyond" else f"{e:.2f}x"   # noqa: E731
        lines.append(f"{n}: the profile ends at {side(p['ends']['low'])} (low side) and {side(p['ends']['high'])} "
                     f"(high side) of the interval's half-width" +
                     (f"; a refit found a {p['lower_by_share']:.2%} lower cost: the calibration wasn't at its minimum "
                      f"along {n}" if p["lower_found"] else ""))
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--result", required=True, help="a calibration output folder")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--params", nargs="+", default=None, help=f"values to profile (default: {' '.join(CANDIDATES)})")
    ap.add_argument("--nfev", type=int, default=PROFILE_NFEV, help="each refit's evaluation budget")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--output", default=None)
    a = ap.parse_args()
    rep = profile(a.result, a.data_dir, a.spec, a.params, a.nfev, a.workers, a.output)
    print("\n".join(words(rep)) or "Nothing profiled: " + json.dumps(rep["skipped"]))


if __name__ == "__main__":
    main()
