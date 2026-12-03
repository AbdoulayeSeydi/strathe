"""
How the calibrated simulation compares with the real vehicle, on the recordings the calibration never saw
(PROJECT_STATUS.md #65). `strathe calibrate` runs it after the fit; `strathe validate` runs it on any result.

The calibration itself is scored on velocity, with the logged orientation fed in (dynamics_model.py's teacher
forcing). This adds what that score can't show:

1. **Position drift.** Predicted velocity, turned into a path with the logged orientation, against the logged
   velocity integrated the same way, from the real state at the start of each window (5-60 s). So it measures the
   drift that velocity error alone causes. Baseline: assuming the vehicle doesn't move (drift = distance travelled).
2. **Orientation.** A free-running replay: the model turns and tilts on its own (the fit's own equations and
   step, fed its own attitude), from the real state every 10 s, driven by the logged forces.
   Roll, pitch and yaw error after 3 and 10 s. Baseline: holding the starting attitude.
3. **Response.** The velocity change over the next second (= the average acceleration over it), predicted against
   measured, from every moment. Baseline: assuming the velocity stays the same. And command steps: when a force or
   torque jumps and then holds, how fast (time to 63% of the change) and how far the velocity responds, model
   against real.
4. **Plots** of all of it, in <result>/validation/, and validation/validation.json with the numbers. The report
   (calibration_report.py) adds a section from them.

    python validation.py --result calibration_output_my_rov --data-dir <logs> --spec vehicle_spec.yaml
"""
from __future__ import annotations

import argparse
from typing import Optional
import json
import math
import os
import sys

import numpy as np
from scipy.spatial.transform import Rotation

from data_split import discover_csv_files, split_by_date
from dynamics_model import CalibrationParameters, SimulationConfig, TrajectoryInputs, simulate_trajectory
from objective import DatasetConfig, load_run
from optimizer import initial_parameters, load_vehicle_spec

DRIFT_HORIZONS_S = (5, 10, 20, 30, 60)
REPORT_DRIFT_S = (10, 30, 60)
ORIENT_WINDOW_S = 10.0
ORIENT_REPORT_S = (3, 10)
RESPONSE_S = 1.0
FIN_WINDOW_S = 30.0   # how long a fin vehicle flies itself before it's compared
FIN_SHORT_WINDOW_S = 5.0     # and over a horizon an unstable vehicle allows
UNSTABLE_DOUBLING_S = 6.0    # errors doubling faster than this: five doublings or more in FIN_WINDOW_S, so a 30 s flight says little about the model
TRIM_WINDOW_S = 10.0         # a deployment's trim: the fin offsets with which the model holds attitude over flights this long, as the vehicle did
MIN_TRIM_WINDOWS = 10        # fewer of those flights in a deployment's other recordings, and a recording keeps the fit's trim
STRAIGHT_TRIM_DEG = 3.0      # the heading trim comes only from those flights whose logged heading changed less than this (#97)
STEADY_TURN_DEG_S = 0.5      # a sample turning slower than this, and moving forward faster than STEADY_SURGE_MPS, is on straight flight
STEADY_SURGE_MPS = 0.5
FLOW_LOOKBACK_S = 10.0       # each flight's sideways water flow from this long before it starts; after this long straight, it starts steady (#97)
STEP_PRE_S, STEP_POST_S = 1.0, 3.0
AXES = ["u", "v", "w", "p", "q", "r"]
AXIS_WORDS = {"u": "forward (surge)", "v": "sideways (sway)", "w": "up/down (heave)", "p": "roll rate",
              "q": "pitch rate", "r": "turning rate (yaw)"}
UNITS = {"u": "m/s", "v": "m/s", "w": "m/s", "p": "rad/s", "q": "rad/s", "r": "rad/s"}
MODELS = ("calibrated", "default")


# ------------------------------------------------------------------ simulation pieces

_LAGGED = {}


def _lagged(run, params):
    """The run with the model's thruster lag applied to its whole recording (objective.with_thruster_lag), cached:
    every window of a recording then starts from the thrusters' real state, as in the calibration."""
    T = float(params.thruster_time_constant_s)
    Ts = float(params.fin_servo_T) if run_has_servo(run) else 0.0
    if T <= 0 and not run_has_servo(run):
        return run
    key = (id(run), T, Ts)
    hit = _LAGGED.get(key)
    if hit is None or hit[0] is not run:
        from objective import with_thruster_lag
        hit = _LAGGED[key] = (run, with_thruster_lag(run, params))
    return hit[1]


def run_has_servo(run) -> bool:
    return getattr(run, "servo", None) is not None


def start_velocity(run, a: int) -> np.ndarray:
    """The real state a replay starts from: the logged velocity, or with the sensor suite (#96) the window start the
    calibration uses (the DVL where it read, the state smoother's estimate elsewhere) and the gyro."""
    if run.channels is None:
        return run.real_nu[a].copy()
    return np.r_[run.anchor_lin[a], run.real_nu[a, 3:6]]


def window_replay(params, vehicle, run, a: int, b: int):
    """Velocity over samples a..b-1, from the real velocity at a, the way the calibration replays it (logged
    orientation fed in), with the model's thruster lag. None if the simulation diverges."""
    run = _lagged(run, params)
    traj = TrajectoryInputs(nu0=start_velocity(run, a), forces_torques=run.forces_torques[a:b],
                            roll_pitch_series=run.roll_pitch[a:b],
                            current_body_series=None if run.current_body is None else run.current_body[a:b],
                            control_series=None if run.controls is None else run.controls[a:b])
    try:
        nu = simulate_trajectory(params, vehicle, SimulationConfig(dt=run.dt), traj).nu
    except (FloatingPointError, ValueError):
        return None
    return nu if np.all(np.isfinite(nu)) else None


def path_from_velocity(nu_lin: np.ndarray, quat: np.ndarray, dt: float) -> np.ndarray:
    """Positions (n,3) from body-frame linear velocity and body->world orientation, starting at 0."""
    vw = Rotation.from_quat(quat).apply(nu_lin)
    return np.vstack([np.zeros(3), np.cumsum(vw[:-1] * dt, axis=0)])


def control_at(run, i: int):
    """Sample i's fin angles and the like, or None for a vehicle without them."""
    c = getattr(run, "controls", None)
    return None if c is None else c[i].tolist()


def world_current(run, i: int):
    """Sample i's water current in world axes (a list), or None in still water."""
    cb = getattr(run, "current_body", None)
    if cb is None or not np.any(cb[i]):
        return None
    return Rotation.from_quat(run.orientation_quat[i]).apply(cb[i]).tolist()


def current_in_body(cw, qx, qy, qz, qw) -> list:
    """A world current in the model's own body axes, R^T cw, for a model integrating its own attitude."""
    r20, r21, r22 = 2 * (qx * qz - qw * qy), 2 * (qy * qz + qw * qx), 1 - 2 * (qx * qx + qy * qy)
    r00, r01, r02 = 1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qw * qz), 2 * (qx * qz + qw * qy)
    r10, r11, r12 = 2 * (qx * qy + qw * qz), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qw * qx)
    return [r00 * cw[0] + r10 * cw[1] + r20 * cw[2], r01 * cw[0] + r11 * cw[1] + r21 * cw[2],
            r02 * cw[0] + r12 * cw[1] + r22 * cw[2]]


def free_run(params, vehicle, run, a: int, n: int, step_s=None, full: bool = False):
    """Roll, pitch, yaw (n,3, rad) with the model integrating its own orientation from the real state at a, driven
    by the logged forces: fast_dynamics.simulate_own_attitude (the calibration's own physics and step, fed the
    model's own attitude), with the model's thruster lag. None if it diverges. full: also (n,6) velocities and (n,)
    depth change, with the model's own attitude turning its velocity."""
    from fast_dynamics import simulate_own_attitude
    run = _lagged(run, params)
    q, vel, sink, bad = simulate_own_attitude(params, vehicle, run, a, n, start_velocity(run, a), physics_dt=step_s)
    if bad is not None:
        return None
    rpy = Rotation.from_quat(q).as_euler("xyz")
    return (rpy, vel, sink) if full else rpy


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def geodesic_deg(q_pred, q_true) -> np.ndarray:
    """The angle of the rotation from one attitude to another (#100 Part 2), in degrees, per sample: arccos of
    (tr(R_pred' R_true) - 1) / 2, clipped to [-1, 1]. Quaternions (n,4) xyzw. Unlike roll/pitch/yaw differences it
    has no gimbal lock and doesn't depend on the angle order."""
    Rp = Rotation.from_quat(np.atleast_2d(q_pred)).as_matrix()
    Rt = Rotation.from_quat(np.atleast_2d(q_true)).as_matrix()
    tr = np.einsum("nji,nji->n", Rp, Rt)
    return np.degrees(np.arccos(np.clip((tr - 1.0) / 2.0, -1.0, 1.0)))


def _summary(x) -> dict:
    x = np.asarray([v for v in x if v is not None and np.isfinite(v)], dtype=float)
    if not len(x):
        return {"n": 0, "median": None, "p25": None, "p75": None, "p90": None}
    return {"n": int(len(x)), "median": float(np.median(x)), "p25": float(np.percentile(x, 25)),
            "p75": float(np.percentile(x, 75)), "p90": float(np.percentile(x, 90))}


# ------------------------------------------------------------------ the four checks

FIX_TOLERANCE_S = 0.5   # a position fix counts for a window's start or end within this much of it


def drift_reference(run):
    """What a window's real displacement is measured with: the logged velocity integrated (the original check), or
    with the sensor suite (#96) the vehicle's own position fixes, independent of the model and of any velocity (a
    horizontal fix, else depth). (label, columns of the channel, its readings (N, k) or None)."""
    if run.channels is None:
        return "the logged velocity, integrated", (0, 1, 2), None
    for ch in run.channels:
        if ch.kind == "position" and "n" in ch.axes:
            return f"the position fixes ({ch.name})", tuple("ned".index(a) for a in ch.axes), ch.values
    for ch in run.channels:
        if ch.kind == "depth":
            return f"depth ({ch.name})", (2,), ch.values
    return None, (), None


def _nearest_fix(vals, i, lo, hi, tol):
    """The valid reading nearest sample i within [lo, hi) and tol samples, or None."""
    best = None
    for k in range(max(lo, i - tol), min(hi, i + tol + 1)):
        if np.all(np.isfinite(vals[k])) and (best is None or abs(k - i) < abs(best - i)):
            best = k
    return best


def trajectory_drift(models: dict, runs: list, vehicle, horizons_s=DRIFT_HORIZONS_S) -> dict:
    """Position error at the end of non-overlapping windows of each horizon, per model, plus the no-motion
    baseline (distance actually travelled). With the sensor suite, against the position fixes (or depth): the
    displacement between the fixes nearest the window's start and end, against the simulated displacement between
    the same samples."""
    out = {"horizons_s": list(horizons_s), "no_motion": [], **{m: [] for m in models}, "diverged": {m: [] for m in models}}
    against = None
    for H in horizons_s:
        ends = {m: [] for m in models}
        travelled, div = [], {m: 0 for m in models}
        for run in runs:
            label, axes, fixes = drift_reference(run)
            if label is None:
                continue
            against = against or label
            n = int(round(H * run.sample_rate_hz))
            tol = int(round(FIX_TOLERANCE_S * run.sample_rate_hz))
            for a in range(0, run.n_samples - n, n):
                b = a + n + 1
                if fixes is None:
                    ia, ib = 0, n
                    real = path_from_velocity(run.real_nu[a:b, :3], run.orientation_quat[a:b], run.dt)
                    disp = real[-1]
                else:
                    ka, kb = _nearest_fix(fixes, a, a, b, tol), _nearest_fix(fixes, b - 1, a, b, tol)
                    if ka is None or kb is None or kb <= ka:
                        continue
                    ia, ib = ka - a, kb - a
                    disp = fixes[kb] - fixes[ka]
                travelled.append(float(np.linalg.norm(disp)))
                for m, p in models.items():
                    nu = window_replay(p, vehicle, run, a, b)
                    if nu is None:
                        div[m] += 1
                        continue
                    pred = path_from_velocity(nu[:, :3], run.orientation_quat[a:b], run.dt)
                    d_pred = (pred[ib] - pred[ia])[list(axes)] if fixes is not None else pred[-1]
                    ends[m].append(float(np.linalg.norm(d_pred - disp)))
        out["no_motion"].append(_summary(travelled))
        for m in models:
            out[m].append(_summary(ends[m]))
            out["diverged"][m].append(div[m])
    out["against"] = against
    return out


def orientation_error(models: dict, runs: list, vehicle, window_s=ORIENT_WINDOW_S, report_s=ORIENT_REPORT_S) -> dict:
    """Roll/pitch/yaw error (deg) after report_s seconds of free-running replay, per model, plus holding the
    starting attitude; and the geodesic error (the angle between the two attitudes, #100 Part 2)."""
    errs = {m: {s: [] for s in report_s} for m in (*models, "hold_start")}
    geo = {m: {s: [] for s in report_s} for m in (*models, "hold_start")}
    div = {m: 0 for m in models}
    windows = 0
    for run in runs:
        n = int(round(window_s * run.sample_rate_hz)) + 1
        logged = Rotation.from_quat(run.orientation_quat).as_euler("xyz")
        for a in range(0, run.n_samples - n + 1, n - 1):
            windows += 1
            real = logged[a:a + n]
            for s in report_s:
                k = int(round(s * run.sample_rate_hz))
                errs["hold_start"][s].append(np.degrees(np.abs(_wrap(real[k] - real[0]))))
                geo["hold_start"][s].append(float(geodesic_deg(run.orientation_quat[a], run.orientation_quat[a + k])[0]))
            for m, p in models.items():
                ang = free_run(p, vehicle, run, a, n)
                if ang is None:
                    div[m] += 1
                    continue
                for s in report_s:
                    k = int(round(s * run.sample_rate_hz))
                    errs[m][s].append(np.degrees(np.abs(_wrap(ang[k] - real[k]))))
                    geo[m][s].append(float(geodesic_deg(Rotation.from_euler("xyz", ang[k]).as_quat(),
                                                        run.orientation_quat[a + k])[0]))
    out = {"window_s": window_s, "report_s": list(report_s), "windows": windows, "diverged": div}
    for m, by_s in errs.items():
        out[m] = {name: [_summary([e[i] for e in by_s[s]]) for s in report_s]
                  for i, name in enumerate(("roll", "pitch", "yaw"))}
        out[m]["geodesic"] = [_summary(geo[m][s]) for s in report_s]
    return out


def response_error(models: dict, runs: list, vehicle, horizon_s=RESPONSE_S) -> dict:
    """RMS error of the velocity change over the next horizon_s, from every window start, per axis; baseline:
    the velocity stays the same (a change of zero)."""
    sq = {m: [] for m in models}
    base = []
    div = {m: 0 for m in models}
    for run in runs:
        n = int(round(horizon_s * run.sample_rate_hz))
        for a in range(0, run.n_samples - n, n):
            real_change = run.real_nu[a + n] - run.real_nu[a]   # NaN on u, v, w where no DVL read (#96)
            base.append(real_change ** 2)
            for m, p in models.items():
                nu = window_replay(p, vehicle, run, a, a + n + 1)
                if nu is None:
                    div[m] += 1
                    continue
                sq[m].append((nu[-1] - run.real_nu[a + n]) ** 2)

    def rms(rows):
        if not rows:
            return np.full(6, np.nan)
        a = np.array(rows)
        with np.errstate(invalid="ignore"):
            return np.array([np.sqrt(np.nanmean(a[:, j])) if np.isfinite(a[:, j]).any() else np.nan
                             for j in range(6)])
    persistence = rms(base)
    out = {"horizon_s": horizon_s, "windows": len(base), "diverged": div,
           "same_velocity_rmse": persistence.tolist()}
    for m in models:
        rm = rms(sq[m])
        with np.errstate(invalid="ignore", divide="ignore"):
            out[m] = {"rmse": rm.tolist(), "skill_vs_same_velocity": (1 - rm / persistence).tolist()}
    return out


def find_steps(F: np.ndarray, rate: float, thresh: float) -> list:
    """Sample indices where a command jumps by at least thresh and holds: steady for STEP_PRE_S before and
    STEP_POST_S after (spread under 15% of the jump). At least STEP_POST_S apart."""
    pre, post = int(round(STEP_PRE_S * rate)), int(round(STEP_POST_S * rate))
    steps, k = [], pre
    while k < len(F) - post:
        before, after = F[k - pre:k], F[k:k + post]
        d = float(np.median(after) - np.median(before))
        if abs(d) >= thresh and before.std() < 0.15 * abs(d) and after.std() < 0.15 * abs(d):
            steps.append(k)
            k += post
        else:
            k += 1
    return steps


def _rise(dv: np.ndarray, final: float, rate: float):
    if final == 0:
        return None
    hit = np.flatnonzero(dv * np.sign(final) >= 0.63 * abs(final))
    return None if not len(hit) else float(hit[0] / rate)


def step_responses(models: dict, runs: list, vehicle) -> dict:
    """Per axis: the command steps found, and for each the time to 63% of the velocity change and its size, real
    against each model (replayed from the real velocity at the step)."""
    out = {}
    allF = np.concatenate([r.forces_torques for r in runs])
    for j, ax in enumerate(AXES):
        span = float(np.percentile(allF[:, j], 95) - np.percentile(allF[:, j], 5))
        rec = {"steps": 0, "real_rise_s": [], "examples": []}
        for m in models:
            rec[f"{m}_rise_s"], rec[f"{m}_size_ratio"] = [], []
        if span < 1e-6 or not any(np.isfinite(r.real_nu[:, j]).any() for r in runs):   # no DVL: not measured (#96)
            out[ax] = rec
            continue
        for run in runs:
            rate = run.sample_rate_hz
            post, tail = int(round(STEP_POST_S * rate)), max(1, int(round(0.5 * rate)))
            d_ = np.diff(run.real_nu[:, j])
            if not np.isfinite(d_).any():
                continue
            noise = float(np.nanstd(d_))
            for k in find_steps(run.forces_torques[:, j], rate, 0.3 * span):
                dv_real = run.real_nu[k:k + post + 1, j] - run.real_nu[k, j]
                if not np.all(np.isfinite(dv_real)):   # a DVL gap across the step
                    continue
                final_real = float(dv_real[-tail:].mean())
                d = float(np.median(run.forces_torques[k:k + post, j]) - np.median(run.forces_torques[k - post // 3:k, j]))
                if abs(final_real) < 3 * noise or np.sign(final_real) != np.sign(d):
                    continue  # the vehicle didn't clearly respond (or something else moved it)
                rec["steps"] += 1
                rec["real_rise_s"].append(_rise(dv_real, final_real, rate))
                ex = {"file": os.path.basename(run.filepath), "start": int(k), "real": dv_real.tolist()}
                for m, p in models.items():
                    nu = window_replay(p, vehicle, run, k, k + post + 1)
                    if nu is None:
                        rec[f"{m}_rise_s"].append(None)
                        rec[f"{m}_size_ratio"].append(None)
                        continue
                    dv = nu[:, j] - nu[0, j]
                    fin = float(dv[-tail:].mean())
                    rec[f"{m}_rise_s"].append(_rise(dv, fin, rate))
                    rec[f"{m}_size_ratio"].append(fin / final_real)
                    ex[m] = dv.tolist()
                rec["examples"].append(ex)
        out[ax] = rec
    summary = {}
    for ax, rec in out.items():
        s = {"steps": rec["steps"], "real_rise_s": _summary(rec["real_rise_s"])["median"]}
        for m in models:
            s[f"{m}_rise_s"] = _summary(rec[f"{m}_rise_s"])["median"]
            s[f"{m}_size_ratio"] = _summary(rec[f"{m}_size_ratio"])["median"]
        summary[ax] = s
    return {"summary": summary, "detail": out}


_LOGGED_DEPTH: dict = {}


def logged_depth(run) -> Optional[np.ndarray]:
    """A depth sensor's readings (depth_<name>, m down) from the recording's own file, when the fit didn't load its sensors (the
    velocity objective): depth is then scored against the vehicle's own depth sensor, not the DVL's velocity integrated. OOI's 2024
    REMUS's DVL read its vertical speed about 1.5 times its depth sensor's (#97). None without one, or if its rows aren't the run's."""
    path = getattr(run, "filepath", None)
    if not path:
        return None
    if path not in _LOGGED_DEPTH:
        _LOGGED_DEPTH[path] = None
        try:
            import pandas as pd
            cols = sorted(c for c in pd.read_csv(path, nrows=0).columns if c.startswith("depth_"))
            if cols:
                _LOGGED_DEPTH[path] = pd.read_csv(path, usecols=[cols[0]])[cols[0]].to_numpy(dtype=float)
        except (OSError, ValueError):
            pass
    d = _LOGGED_DEPTH[path]
    return d if d is not None and len(d) == run.n_samples else None


def _real_sink(run, a: int, n: int) -> Optional[np.ndarray]:
    """How far the vehicle really sank over a window: from a depth sensor, else from its logged velocity. None if neither reads."""
    for ch in run.channels or []:
        if ch.kind == "depth":
            d = np.asarray(ch.values[a:a + n, 0], dtype=float)
            if np.isfinite(d[[0, -1]]).all():
                return d - d[0]
            return None
    logged = logged_depth(run)
    if logged is not None:
        d = logged[a:a + n]
        return d - d[0] if np.isfinite(d[[0, -1]]).all() else None
    lin = run.real_nu[a:a + n, :3]
    if not np.isfinite(lin).all():
        return None
    return path_from_velocity(lin, run.orientation_quat[a:a + n], run.dt)[:, 2]


def attitude_drift(params, vehicle, run, window_s: float = TRIM_WINDOW_S) -> tuple:
    """((3,) sum over the recording's window_s flights of the model's roll, pitch and heading at the end less the logged ones, rad;
    flights flown): the model flying itself from each window's real start on the logged fins, as fin_free_run flies it."""
    n = int(round(window_s * run.sample_rate_hz)) + 1
    logged = Rotation.from_quat(run.orientation_quat).as_euler("xyz")
    total, count = np.zeros(3), 0
    for a in range(0, run.n_samples - n + 1, n - 1):
        got = free_run(params, vehicle, run, a, n)
        if got is None:
            continue
        total += _wrap(got[-1] - logged[a + n - 1])
        count += 1
    return total, count


TRIM_NAMES = ("fin_bias_roll", "fin_bias_pitch", "fin_bias_yaw")


def _shifted(params, d):
    from dataclasses import replace
    return replace(params, **{k: getattr(params, k) + float(x) for k, x in zip(TRIM_NAMES, d)})


def _drift_and_slope(params, vehicle, runs: list) -> tuple:
    """Per recording: (drift sum (3,), flights, d drift / d bias (3, 3)), by finite differences of 0.5 degrees."""
    eps = math.radians(0.5)
    base = [attitude_drift(params, vehicle, r) for r in runs]
    moved = [[attitude_drift(_shifted(params, np.eye(3)[k] * eps), vehicle, r)[0] for r in runs] for k in range(3)]
    return [(g, c, np.stack([(moved[k][i] - g) / eps for k in range(3)], axis=1)) for i, (g, c) in enumerate(base)]


def _solve(lin: list, use: list) -> tuple:
    """(bias change (3,), axes moved): the change that zeroes the summed drift over recordings `use`, on the axes the biases move."""
    G = sum(lin[i][0] for i in use)
    J = sum(lin[i][2] for i in use)
    axes = [k for k in range(3) if np.abs(J[:, k]).max() > 1e-6 * max(np.abs(J).max(), 1e-12)]
    d = np.zeros(3)
    if axes:
        d[axes] = -np.linalg.lstsq(J[:, axes], G, rcond=None)[0]
    return d, axes


def _straight_flights(run, window_s: float = TRIM_WINDOW_S) -> list:
    """Start samples of the recording's window_s flights (as attitude_drift steps them) whose logged heading changed by less than
    STRAIGHT_TRIM_DEG."""
    n = int(round(window_s * run.sample_rate_hz)) + 1
    psi = Rotation.from_quat(run.orientation_quat).as_euler("xyz")[:, 2]
    return [a for a in range(0, run.n_samples - n + 1, n - 1) if abs(_wrap(psi[a + n - 1] - psi[a])) < math.radians(STRAIGHT_TRIM_DEG)]


def _heading_drift(params, vehicle, flights: list, window_s: float = TRIM_WINDOW_S) -> tuple:
    """(sum of the model's heading at the end less the logged one, rad; flights flown) over flights [(run, start)]."""
    total, count = 0.0, 0
    for run, a in flights:
        n = int(round(window_s * run.sample_rate_hz)) + 1
        got = free_run(params, vehicle, run, a, n)
        if got is None:
            continue
        total += float(_wrap(got[-1, 2] - Rotation.from_quat(run.orientation_quat[a + n - 1]).as_euler("xyz")[2]))
        count += 1
    return total, count


def straight_heading_trim(params, vehicle, runs: list) -> tuple:
    """(params with fin_bias_yaw moved, straight flights used): the rudder trim with which the model ends the runs' straight
    TRIM_WINDOW_S flights as often right of the logged heading as left, by two secant steps of 0.5 degrees. Every flight counts
    for roll and pitch, but not for heading: OOI's 2019 REMUS logs turn right nearly throughout (rudder +0.2 to +13.5 degrees),
    the trim that zeroes a flight's heading error follows its turn rate (correlation +0.65), so a trim set on every flight left
    the model flying a steady false turn on straight lines, +10.5 degrees in 30 s (#97). With fewer than MIN_TRIM_WINDOWS
    straight flights the params come back unchanged."""
    from dataclasses import replace
    flights = [(r, a) for r in runs for a in _straight_flights(r)]
    if len(flights) < MIN_TRIM_WINDOWS:
        return params, 0
    eps, count = math.radians(0.5), 0
    for _ in range(2):
        g, count = _heading_drift(params, vehicle, flights)
        if count == 0:
            return params, 0
        g2, _ = _heading_drift(replace(params, fin_bias_yaw=params.fin_bias_yaw + eps), vehicle, flights)
        if abs(g2 - g) < 1e-9:
            break
        params = replace(params, fin_bias_yaw=params.fin_bias_yaw - g * eps / (g2 - g))
    return params, count


def sideways_offset(run) -> Optional[float]:
    """The recording's mean velocity over ground along the hull's level sideways axis on straight flight (m/s), or None without
    a logged sway or straight flight. A vehicle flying straight moves with the water, so a steady sideways velocity there is water the model doesn't know
    of, or a velocity sensor mounted slightly turned; either way the model flies it in still water and crabs off course. On OOI's
    REMUS logs it is -0.23 to +0.17 m/s. Each recording flies one heading, so a world current can't be told from a sideways offset
    fixed to the hull; fitting a current gave 0.7-1.1 m/s, which surge over ground (1.52 m/s on every heading) rules out (#97)."""
    v, R = run.real_nu, Rotation.from_quat(run.orientation_quat)
    if run.n_samples < 2:
        return None
    rate = np.abs(np.gradient(np.unwrap(R.as_euler("xyz")[:, 2]))) * run.sample_rate_hz
    ok = (rate < math.radians(STEADY_TURN_DEG_S)) & np.isfinite(v[:, 1]) & (np.abs(np.nan_to_num(v[:, 0])) > STEADY_SURGE_MPS)
    if not ok.any():
        return None
    side = R[ok].apply(np.tile([0.0, 1.0, 0.0], (int(ok.sum()), 1)))   # the hull's sideways axis, level
    side[:, 2] = 0.0
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
    return float(np.mean(np.sum(R[ok].apply(np.nan_to_num(v[ok, :3])) * side, axis=1)))


def with_sideways_offsets(runs: list) -> tuple:
    """(runs, {recording: offset m/s}): each recording with its sideways_offset added to its body-axis water current."""
    from dataclasses import replace
    out, notes = [], {}
    for r in runs:
        b = sideways_offset(r)
        if b is None:
            out.append(r)
            continue
        cb = np.zeros((r.n_samples, 3)) if r.current_body is None else np.array(r.current_body, dtype=float)
        cb[:, 1] += b
        out.append(replace(r, current_body=cb))
        notes[os.path.basename(r.filepath)] = round(b, 3)
    return out, notes


def _level_side_velocity(run) -> np.ndarray:
    """(N,) velocity over ground along the hull's level sideways axis, m/s (NaN where the sway isn't logged)."""
    R = Rotation.from_quat(run.orientation_quat)
    side = R.apply(np.tile([0.0, 1.0, 0.0], (run.n_samples, 1)))
    side[:, 2] = 0.0
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
    out = np.sum(R.apply(np.nan_to_num(run.real_nu[:, :3])) * side, axis=1)
    return np.where(np.isfinite(run.real_nu[:, 1]), out, np.nan)


def _steady_so_far(run) -> np.ndarray:
    """(N,) bool: sample i is on straight flight, judged only from samples up to i (heading change since i-1 under
    STEADY_TURN_DEG_S, moving forward faster than STEADY_SURGE_MPS, sway logged)."""
    psi = Rotation.from_quat(run.orientation_quat).as_euler("xyz")[:, 2]
    rate = np.r_[np.inf, np.abs(_wrap(np.diff(psi)))] * run.sample_rate_hz
    return (rate < math.radians(STEADY_TURN_DEG_S)) & np.isfinite(run.real_nu[:, 1]) & (np.abs(np.nan_to_num(run.real_nu[:, 0])) > STEADY_SURGE_MPS)


def flight_from(run, a: int, prepared: Optional[tuple] = None):
    """The recording as a flight from sample a sees it, using nothing logged after a: a steady sideways water flow, the mean
    level sideways velocity over ground on the straight samples of the FLOW_LOOKBACK_S before a (at least half of them), else the
    recording's sideways_offset. After FLOW_LOOKBACK_S of straight flight up to and including a, it starts moving with the water
    sideways and not turning: at 1 Hz the gyro's sample of a vehicle holding a line is mostly its wobble, and OOI's REMUS logs
    held their lines through rudder the model would follow (#97). prepared: (_steady_so_far, _level_side_velocity, offset)."""
    from dataclasses import replace
    steady, side, offset = prepared if prepared is not None else (_steady_so_far(run), _level_side_velocity(run), sideways_offset(run))
    k = int(round(FLOW_LOOKBACK_S * run.sample_rate_hz))
    lo = max(0, a - k)
    use = steady[lo:a]
    if use.sum() >= max(3, k // 2):
        b = float(np.mean(side[lo:a][use]))
    elif offset is not None:
        b = offset
    else:
        return run
    cb = np.zeros((run.n_samples, 3)) if run.current_body is None else np.array(run.current_body, dtype=float)
    cb[:, 1] += b
    out = replace(run, current_body=cb)
    if a - lo >= k and bool(np.all(steady[lo:a + 1])):
        q = Rotation.from_quat(run.orientation_quat[a])
        level = q.apply([0.0, 1.0, 0.0])
        level[2] = 0.0
        level /= max(float(np.linalg.norm(level)), 1e-9)
        nu = run.real_nu.copy()
        nu[a, 1] = b * float(q.inv().apply(level)[1])
        nu[a, 5] = 0.0
        out = replace(out, real_nu=nu)
        if getattr(run, "anchor_lin", None) is not None and run.channels is not None:
            lin = np.array(run.anchor_lin, dtype=float)
            lin[a, 1] = nu[a, 1]
            out = replace(out, anchor_lin=lin)
    return out


def retrim_by_deployment(params, vehicle, runs: list) -> tuple:
    """([params for each run], {deployment: what was done}): each held-out recording flown at its deployment's own trim. A vehicle
    is re-ballasted between deployments, so the same vehicle needs different fin angles to hold it (OOI's REMUS 600s: elevator trims
    4 degrees apart, #97). The trim is the fin biases with which the model, flying itself TRIM_WINDOW_S at a time on the logged fins,
    ends as often above the logged roll, pitch and heading as below. Each recording's comes from its deployment's OTHER recordings,
    so no recording is scored at a trim its own flights set; with fewer than MIN_TRIM_WINDOWS of those flights, it keeps the fit's.
    Two Gauss-Newton steps, the second from all the deployment's recordings. A first form matched one-step moment residuals on samples
    holding steady: at 1 Hz it read OOI's 2024 deployment's rudder trim 1.2 degrees past this, and sent its 30 s flights 16 degrees off
    in heading (#97). An axis the biases can't move keeps its bias. The heading trim is then set again from the other recordings'
    straight flights only (straight_heading_trim), where there are MIN_TRIM_WINDOWS of them."""
    out, notes = [params] * len(runs), {}
    for date in sorted({r.date or "" for r in runs}):
        idx = [i for i, r in enumerate(runs) if (r.date or "") == date]
        group = [runs[i] for i in idx]
        lin = _drift_and_slope(params, vehicle, group) if len(group) > 1 else []
        flights = [c for _g, c, _J in lin]
        first, _ = _solve(lin, range(len(group))) if lin else (np.zeros(3), [])
        lin2 = _drift_and_slope(_shifted(params, first), vehicle, group) if lin else []
        per, moved = {}, set()
        for j, i in enumerate(idx):
            others = [k for k in range(len(group)) if k != j]
            if not lin or sum(flights[k] for k in others) < MIN_TRIM_WINDOWS:
                continue
            d, axes = _solve(lin2, others)
            d = np.where([k in axes for k in range(3)], first + d, 0.0)
            out[i] = _shifted(params, d)
            per[os.path.basename(runs[i].filepath)] = [round(math.degrees(float(x)), 3) for x in d]
            moved |= set(axes)
        straight = {}
        for j, i in enumerate(idx):
            p, used = straight_heading_trim(out[i], vehicle, [group[k] for k in range(len(group)) if k != j])
            if used:
                out[i] = p
                straight[os.path.basename(runs[i].filepath)] = round(math.degrees(p.fin_bias_yaw - params.fin_bias_yaw), 3)
        trims = np.array(list(per.values())) if per else np.zeros((0, 3))
        notes[date or "undated"] = {"retrimmed": bool(per or straight), "recordings": len(group), "trimmed_recordings": len(per),
                                    "flights": int(sum(flights)), "window_s": TRIM_WINDOW_S, "per_recording_deg": per,
                                    "heading_from_straight_flights_deg": straight,
                                    **{f"{w}_deg": (round(float(np.median(trims[:, k])), 3) if per and k in moved else None)
                                       for k, w in enumerate(("roll", "pitch", "yaw"))},
                                    **{f"{w}_spread_deg": (round(float(np.ptp(trims[:, k])), 3) if per and k in moved else None)
                                       for k, w in enumerate(("roll", "pitch", "yaw"))}}
        if straight:
            notes[date or "undated"]["yaw_deg"] = round(float(np.median(list(straight.values()))), 3)
            notes[date or "undated"]["yaw_spread_deg"] = round(float(np.ptp(list(straight.values()))), 3)
    return out, notes


# Holding course is hard to beat on a straight line: an autopilot logged the fins that kept it there, and any model flying them open loop
# drifts. Where the vehicle really turned, holding course is the wrong answer and the model has to earn its keep: windows whose logged
# heading changed by more than this are scored on their own (#97: OOI's REMUS rows fly mostly straight, and lost to holding course there).
TURNED_DEG = 30.0


def fin_flights(params, models: dict, runs: list, vehicle) -> dict:
    """The fin flights validation reports: each unseen deployment at its own trim (retrim_by_deployment), each flight in the
    sideways flow just before it (flight_from), and the fit as it came beside them. Under fin_fit.MIN_SPEED_MPS (the held-out
    recordings' median speed) neither is read: the fins have so little authority that the noise in a recording reads as a
    trim of several degrees, and a vehicle's own sideslip as a current. On Prestero's REMUS at 0.26 m/s, with no current and
    no change of trim, they invented trims of 4-8 degrees and took 30 s heading from 2.8 to 6.0 degrees (triage, 2 Dec:
    T-prestero-slow). Those flights are flown as the fit came, and the result says why."""
    from fin_fit import MIN_SPEED_MPS
    speed = float(np.nanmedian(np.concatenate([r.real_nu[:, 0] for r in runs])))
    if np.isfinite(speed) and speed < MIN_SPEED_MPS:
        return {"sideways_offsets_mps": {}, "fin_retrim": {},
                "fin_slow": {"speed_m_s": round(speed, 3), "below_m_s": MIN_SPEED_MPS},
                "fin_free_run": fin_free_run(models, runs, vehicle),
                "fin_free_run_short": fin_free_run(models, runs, vehicle, window_s=FIN_SHORT_WINDOW_S)}
    out = {}
    flown, out["sideways_offsets_mps"] = with_sideways_offsets(runs)
    trimmed, out["fin_retrim"] = retrim_by_deployment(params, vehicle, flown)
    per = {"calibrated": trimmed} if any(v["retrimmed"] for v in out["fin_retrim"].values()) else None
    out["fin_free_run"] = fin_free_run(models, runs, vehicle, run_params=per, flow=True)
    out["fin_free_run_short"] = fin_free_run(models, runs, vehicle, window_s=FIN_SHORT_WINDOW_S, run_params=per, flow=True)
    if per or out["sideways_offsets_mps"]:
        out["fin_free_run_as_trained"] = fin_free_run(models, runs, vehicle)   # the fit as it came: no trim, no offset
    return out


def fin_free_run(models: dict, runs: list, vehicle, window_s: float = FIN_WINDOW_S, run_params: Optional[dict] = None,
                 flow: bool = False) -> dict:
    """A fin vehicle flying itself from each window's real start, on the logged fin angles: heading, pitch, depth and turn rate at
    the end, against assuming it holds its heading and pitch and carries straight on. The fit's own score feeds the logged pitch
    back in, which hides what the elevator does to depth, so this is the check that counts. run_params: {model: [params for each
    run]}, for a model flown at each deployment's own trim (retrim_by_deployment). flow: each flight flown as flight_from sees
    it, in the sideways water flow just before it and, after straight flight, from a steady start."""
    keys = ("heading_deg", "pitch_deg", "depth_m", "turn_rate_rad_s")
    errs = {m: {k: [] for k in keys} for m in (*models, "straight_on")}
    turning = {m: [] for m in (*models, "straight_on")}     # heading, on windows where the vehicle really turned
    div = {m: 0 for m in models}
    windows = 0
    for i, run in enumerate(runs):
        n = int(round(window_s * run.sample_rate_hz)) + 1
        logged = Rotation.from_quat(run.orientation_quat).as_euler("xyz")
        prepared = (_steady_so_far(run), _level_side_velocity(run), sideways_offset(run)) if flow else None
        for a in range(0, run.n_samples - n + 1, n - 1):
            sink = _real_sink(run, a, n)
            flight = flight_from(run, a, prepared) if flow else run
            windows += 1
            real = logged[a:a + n]
            r_end = run.real_nu[a + n - 1, 5]
            hold = errs["straight_on"]
            hold["heading_deg"].append(float(np.degrees(abs(_wrap(real[-1, 2] - real[0, 2])))))
            turned = hold["heading_deg"][-1] > TURNED_DEG
            got_all = {}
            hold["pitch_deg"].append(float(np.degrees(abs(_wrap(real[-1, 1] - real[0, 1])))))
            hold["turn_rate_rad_s"].append(float(abs(r_end - run.real_nu[a, 5])))
            if sink is not None:
                speed = run.real_nu[a, 0] if np.isfinite(run.real_nu[a, 0]) else 0.0
                hold["depth_m"].append(float(abs(sink[-1] + speed * math.sin(real[0, 1]) * window_s)))
            for m, p in models.items():
                if run_params and m in run_params:
                    p = run_params[m][i]
                got = free_run(p, vehicle, flight, a, n, full=True)
                if got is None:
                    div[m] += 1
                    continue
                rpy, vel, z = got
                e = errs[m]
                e["heading_deg"].append(float(np.degrees(abs(_wrap(rpy[-1, 2] - real[-1, 2])))))
                got_all[m] = e["heading_deg"][-1]
                e["pitch_deg"].append(float(np.degrees(abs(_wrap(rpy[-1, 1] - real[-1, 1])))))
                e["turn_rate_rad_s"].append(float(abs(vel[-1, 5] - r_end)))
                if sink is not None:
                    e["depth_m"].append(float(abs(z[-1] - sink[-1])))
            if turned and len(got_all) == len(models):      # the same windows for every model and for holding course
                for m, h in got_all.items():
                    turning[m].append(h)
                turning["straight_on"].append(hold["heading_deg"][-1])
    out = {"window_s": window_s, "windows": windows, "diverged": div}
    for m, by in errs.items():
        out[m] = {k: _summary(v) for k, v in by.items()}
    out["turning"] = {"turned_deg": TURNED_DEG, "windows": len(turning["straight_on"]),
                      **{m: _summary(v) for m, v in turning.items()}}
    return out


def dvl_against_depth(runs: list) -> Optional[dict]:
    """sensor_ingest.dvl_vs_depth over the held-out recordings that log a depth sensor and a DVL, run end to end. None without both."""
    import sensor_ingest as si
    t, d, R, v, t0 = [], [], [], [], 0.0
    for r in runs:
        depth = logged_depth(r)
        if depth is None:
            depth = next((np.asarray(ch.values[:, 0], dtype=float) for ch in (r.channels or []) if ch.kind == "depth"), None)
        if depth is None or not np.isfinite(r.real_nu[:, 2]).any():
            continue
        t.append(t0 + np.arange(r.n_samples) * r.dt)
        t0 = t[-1][-1] + 1000.0      # far apart, so smoothing and the rate never span two recordings
        d.append(depth)
        R.append(Rotation.from_quat(r.orientation_quat).as_matrix())
        v.append(r.real_nu[:, :3])
    if not t:
        return None
    return si.dvl_vs_depth(np.concatenate(t), np.concatenate(d), np.concatenate(R), np.concatenate(v))


def fin_stability(params, vehicle, speed: float) -> dict:
    """How fast an error grows about straight flight with the fins centred: the largest eigenvalue over sway, heave, the rates, roll and pitch. A
    vehicle that's unstable with its fins held can't be flown far open loop by any model, even a perfect one: Prestero's REMUS doubles an error
    every 0.7 s, so logging its fins at 10 Hz alone sends it 129 degrees from itself in 30 s (#97)."""
    from dynamics_model import compute_acceleration
    ctl = [0.0] * vehicle.actuators.width

    def f(x):
        v = np.r_[speed, x[:5]]
        a = compute_acceleration(params, vehicle, v, np.zeros(6), x[5], x[6], None, ctl)[0]
        return np.r_[a[1:], x[2] + x[4] * math.tan(x[6]) * math.cos(x[5]), x[3] * math.cos(x[5]) - x[4] * math.sin(x[5])]
    J, h = np.zeros((7, 7)), 1e-5
    for i in range(7):
        e = np.zeros(7)
        e[i] = h
        J[:, i] = (f(e) - f(-e)) / (2 * h)
    growth = float(np.linalg.eigvals(J).real.max())
    return {"speed_m_s": float(speed), "growth_per_s": growth, "doubling_s": math.log(2) / growth if growth > 1e-9 else None}


def fin_steps(models: dict, runs: list, vehicle, act) -> dict:
    """Steps of the steering and pitching fins, and the turn or pitch rate each caused, real against the model."""
    from fin_fit import group_angle
    out = {}
    for group, word, j in ((0, "steering", 5), (1, "pitching", 4)):
        idx = [i for i, f in enumerate(act.fins) if f.group == group]
        if not idx:
            continue
        real, sim = [], {m: [] for m in models}
        for run in runs:
            rate = run.sample_rate_hz
            post = int(round(STEP_POST_S * rate))
            ang = group_angle(run, idx)
            span = float(np.percentile(ang, 95) - np.percentile(ang, 5))
            if span < 1e-3:
                continue
            for k in find_steps(ang, rate, .3 * span):
                dv = float(run.real_nu[k + post, j] - run.real_nu[k, j])
                if not np.isfinite(dv) or abs(dv) < 1e-4:
                    continue
                real.append(dv)
                for m, p in models.items():
                    nu = window_replay(p, vehicle, run, k, k + post + 1)
                    sim[m].append(None if nu is None else float(nu[-1, j] - nu[0, j]) / dv)
        out[word] = {"steps": len(real), **{f"{m}_size_ratio": _summary(sim[m])["median"] for m in models}}
    return out


# ------------------------------------------------------------------ plots

def _plt():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        return plt
    except Exception:
        return None


COLORS = {"real": "#222222", "calibrated": "#1f77b4", "default": "#d62728", "no_motion": "#999999"}


def pick_runs(models: dict, runs: list, vehicle, zero_rmse: np.ndarray) -> dict:
    """Best, typical and worst held-out recording by the calibrated model's mean skill over the six axes (whole-run
    replay, as the calibration is scored)."""
    scored = []
    for run in runs:
        nu = window_replay(models["calibrated"], vehicle, run, 0, run.n_samples)
        if nu is None:
            scored.append((-np.inf, run))
            continue
        with np.errstate(invalid="ignore"):
            rmse = np.sqrt(np.nanmean((nu - run.real_nu) ** 2, axis=0))   # u, v, w NaN with no DVL (#96)
            sk = 1 - rmse / zero_rmse
        scored.append((float(np.nanmean(sk)) if np.isfinite(sk).any() else -np.inf, run))
    scored.sort(key=lambda t: t[0])
    return {"worst": scored[0][1], "typical": scored[len(scored) // 2][1], "best": scored[-1][1]}


def plot_velocity(plt, models, run, vehicle, path, title):
    t = np.arange(run.n_samples) * run.dt
    fig, axs = plt.subplots(6, 1, figsize=(11, 13), sharex=True)
    preds = {m: window_replay(p, vehicle, run, 0, run.n_samples) for m, p in models.items()}
    for j, ax in enumerate(AXES):
        a = axs[j]
        a.plot(t, run.real_nu[:, j], color=COLORS["real"], lw=1.2, label="real vehicle")
        for m, nu in preds.items():
            if nu is not None:
                a.plot(t, nu[:, j], color=COLORS[m], lw=1, alpha=0.85, label=f"{m} simulation")
        a.set_ylabel(f"{AXIS_WORDS[ax]}\n[{UNITS[ax]}]", fontsize=8)
        a.grid(alpha=0.3)
    axs[0].legend(loc="upper right", fontsize=8)
    axs[-1].set_xlabel("time [s]")
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_trajectory(plt, models, run, vehicle, path, title):
    t = np.arange(run.n_samples) * run.dt
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.2))
    label, axes, fixes = drift_reference(run)
    if fixes is None:
        real = path_from_velocity(run.real_nu[:, :3], run.orientation_quat, run.dt)
        lab = "real vehicle (its logged velocity, integrated)"
        a1.plot(real[:, 0], real[:, 1], color=COLORS["real"], lw=1.5, label=lab)
        a2.plot(t, real[:, 2], color=COLORS["real"], lw=1.5, label=lab)
        origin = np.zeros(3)
    else:   # the sensor suite (#96): the vehicle's own fixes, the simulated path started at the first one
        ok = np.all(np.isfinite(fixes), axis=1)
        k0 = int(np.flatnonzero(ok)[0]) if ok.any() else 0
        lab = f"real vehicle ({label})"
        full = np.full((run.n_samples, 3), np.nan)
        full[:, list(axes)] = fixes
        if 0 in axes:
            a1.plot(full[ok, 0] - full[k0, 0], full[ok, 1] - full[k0, 1], ".", color=COLORS["real"], ms=3, label=lab)
        if 2 in axes:
            a2.plot(t[ok], full[ok, 2] - full[k0, 2], ".", color=COLORS["real"], ms=3, label=lab)
        origin = k0
    for m, p in models.items():
        nu = window_replay(p, vehicle, run, 0, run.n_samples)
        if nu is None:
            continue
        pp = path_from_velocity(nu[:, :3], run.orientation_quat, run.dt)
        if fixes is not None:
            pp = pp - pp[origin]
        a1.plot(pp[:, 0], pp[:, 1], color=COLORS[m], lw=1.1, label=f"{m} simulation")
        a2.plot(t, pp[:, 2], color=COLORS[m], lw=1.1, label=f"{m} simulation")
    a1.plot([0], [0], "o", color="k", ms=4)
    a1.set_xlabel("x [m]"); a1.set_ylabel("y [m]"); a1.set_title("path seen from above", fontsize=10)
    a1.axis("equal"); a1.grid(alpha=0.3); a1.legend(fontsize=8)
    a2.set_xlabel("time [s]"); a2.set_ylabel("z [m] (the logs' vertical axis)"); a2.set_title("vertical", fontsize=10)
    a2.grid(alpha=0.3)
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_drift(plt, drift: dict, path):
    H = drift["horizons_s"]
    fig, a = plt.subplots(figsize=(7.5, 4.8))
    for key, label in (("no_motion", "assuming it doesn't move"), ("default", "default physics"),
                       ("calibrated", "calibrated")):
        med = [s["median"] for s in drift[key]]
        lo = [s["p25"] for s in drift[key]]
        hi = [s["p75"] for s in drift[key]]
        if any(v is None for v in med):
            continue
        a.plot(H, med, "o-", color=COLORS[key], label=label)
        a.fill_between(H, lo, hi, color=COLORS[key], alpha=0.15)
    a.set_xlabel("prediction horizon [s]")
    a.set_ylabel("position error at the end [m]\n(median; band = middle half)")
    a.set_title("Position drift on unseen recordings", fontsize=11)
    a.grid(alpha=0.3); a.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_orientation(plt, models, run, vehicle, path, title, window_s=ORIENT_WINDOW_S):
    """The calibrated model only: default physics tumbles and would hide everything (its numbers are in the
    report). Yaw is unwrapped so a turn through 180 deg isn't drawn as a jump."""
    t = np.arange(run.n_samples) * run.dt
    logged = np.degrees(Rotation.from_quat(run.orientation_quat).as_euler("xyz"))
    logged[:, 2] = np.degrees(np.unwrap(np.radians(logged[:, 2])))
    models = {"calibrated": models["calibrated"]}
    fig, axs = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    n = int(round(window_s * run.sample_rate_hz)) + 1
    for i, name in enumerate(("roll", "pitch", "yaw")):
        axs[i].plot(t, logged[:, i], color=COLORS["real"], lw=1.2, label="real vehicle")
        axs[i].set_ylabel(f"{name} [deg]")
        axs[i].grid(alpha=0.3)
    for m, p in models.items():
        first = True
        for a in range(0, run.n_samples - n + 1, n - 1):
            ang = free_run(p, vehicle, run, a, n)
            if ang is None:
                continue
            ang = np.degrees(ang)
            ang[:, 2] = logged[a, 2] + np.degrees(np.unwrap(_wrap(np.radians(ang[:, 2] - logged[a, 2]))))
            for i in range(3):
                axs[i].plot(t[a:a + n], ang[:, i], color=COLORS[m], lw=1, alpha=0.85,
                            label=f"{m} simulation (restarted every {window_s:g} s)" if first and i == 0 else None)
            first = False
    axs[0].legend(fontsize=8, loc="upper right")
    axs[-1].set_xlabel("time [s]")
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_steps(plt, steps: dict, rate: float, path):
    axes = [ax for ax in AXES if steps["detail"][ax]["examples"]]
    if not axes:
        return False
    fig, axs = plt.subplots(1, len(axes), figsize=(4 * len(axes), 3.8), squeeze=False)
    for a, ax in zip(axs[0], axes):
        exs = steps["detail"][ax]["examples"]
        ex = exs[len(exs) // 2]
        t = np.arange(len(ex["real"])) / rate
        a.plot(t, ex["real"], color=COLORS["real"], lw=1.5, label="real vehicle")
        for m in MODELS:
            if m in ex:
                a.plot(t, ex[m], color=COLORS[m], lw=1.1, label=f"{m} simulation")
        a.set_title(f"{AXIS_WORDS[ax]}: a command step\n({len(exs)} found)", fontsize=9)
        a.set_xlabel("time after the step [s]")
        a.set_ylabel(f"change in velocity [{UNITS[ax]}]", fontsize=8)
        a.grid(alpha=0.3)
    axs[0][0].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True


# ------------------------------------------------------------------ driver

def dataset_config_from_metrics(metrics: dict, rate_override=None, actuators=None, thruster_dynamics=None) -> DatasetConfig:
    obj = metrics.get("objective") or {}
    rate = rate_override or obj.get("sampling_rate_hz") or 10.0
    offset = tuple(obj.get("torque_reference_offset_m") or (0.0, 0.0, 0.0))
    cur = obj.get("current_world_mps")
    by_file = obj.get("current_by_file")
    return DatasetConfig(float(rate), offset, None if not cur or not any(cur) else tuple(cur),
                         None if not by_file else tuple((f, tuple(c)) for f, c in by_file),
                         sensors=tuple(obj.get("sensors") or ("auto",)),
                         use_accelerometer=bool(obj.get("use_accelerometer", False)), actuators=actuators,
                         thruster_dynamics=thruster_dynamics)


def sensor_anchors(metrics: dict, runs: list, params, vehicle) -> Optional[dict]:
    """The sensor suite (#96): each held-out window's starting velocity, as the calibration set them (the smoother
    with the calibrated values and the noise it chose)."""
    from run_calibration import sensor_runs_from_metrics
    return sensor_runs_from_metrics(runs, metrics, params, vehicle)


def validate(result_dir: str, data_dir: str, spec_path: str, rate=None, plots: bool = True) -> dict:
    with open(os.path.join(result_dir, "metrics.json"), encoding="utf-8") as f:
        metrics = json.load(f)
    import yaml
    with open(os.path.join(result_dir, "calibrated_parameters.yaml"), encoding="utf-8") as f:
        params = CalibrationParameters(**yaml.safe_load(f)["parameters"])
    spec = load_vehicle_spec(spec_path)
    vehicle = spec.vehicle
    dc = dataset_config_from_metrics(metrics, rate, spec.vehicle.actuators, spec.vehicle.thruster_dynamics)
    from dataclasses import replace as _replace
    from run_calibration import _sensor_mounts
    dc = _replace(dc, lever_arms=_sensor_mounts(spec))   # the sensors' mounts (#96)
    held_dates = (metrics.get("dataset") or {}).get("heldout_dates")
    split = split_by_date(discover_csv_files(data_dir)[0], heldout_dates=held_dates)
    runs = [load_run(f, dc) for f in split.heldout_files]
    anchoring = sensor_anchors(metrics, runs, params, vehicle)
    models = {"calibrated": params, "default": initial_parameters(spec)}
    out_dir = os.path.join(result_dir, "validation")
    os.makedirs(out_dir, exist_ok=True)
    res = {"heldout_dates": split.heldout_groups, "heldout_recordings": len(runs),
           "sampling_rate_hz": dc.sampling_rate_hz,
           "trajectory": trajectory_drift(models, runs, vehicle),
           "orientation": orientation_error(models, runs, vehicle),
           "response": response_error(models, runs, vehicle),
           "notes": [("Position drift integrates predicted and logged velocity with the logged orientation, so it is "
                      "the drift velocity error alone causes, measured against the logs' own velocity.")
                     if anchoring is None else
                     ("Position drift is measured against the vehicle's own position fixes (or depth): the simulated "
                      "displacement between the fixes nearest each window's start and end against theirs, so it "
                      "checks the model against an independent measurement, not against a velocity. Each window "
                      "starts from the calibration's estimate of the real velocity (SENSORS.md)."),
                     "Orientation comes from a free-running replay: the model turns and tilts on its own, from the "
                     "real state every 10 s. The calibration itself is scored with the logged orientation fed in."],
           "plots": []}
    steps = step_responses(models, runs, vehicle)
    res["steps"] = steps["summary"]
    if vehicle.actuators is not None and vehicle.actuators.fins:
        res.update(fin_flights(params, models, runs, vehicle))
        speed = float(np.nanmedian(np.concatenate([r.real_nu[:, 0] for r in runs])))
        if "calibrated" in models and np.isfinite(speed):
            res["fin_stability"] = fin_stability(models["calibrated"], vehicle, speed)
        res["fin_steps"] = fin_steps(models, runs, vehicle, vehicle.actuators)
        res["dvl_vs_depth"] = dvl_against_depth(runs)
    if anchoring is not None:
        res["sensor_suite"] = {"anchoring": anchoring, "drift_against": res["trajectory"].get("against")}
    plt = _plt() if plots else None
    if plt is None and plots:
        res["notes"].append("No plots: matplotlib isn't installed (pip install matplotlib).")
    if plt is not None:
        with np.errstate(invalid="ignore"):
            zero = np.sqrt(np.nanmean(np.concatenate([r.real_nu for r in runs]) ** 2, axis=0))
        zero[~(zero >= 1e-9)] = 1e-9
        picks = pick_runs(models, runs, vehicle, zero)
        for which, run in picks.items():
            name = os.path.splitext(os.path.basename(run.filepath))[0]
            p = f"velocity_{which}.png"
            plot_velocity(plt, models, run, vehicle, os.path.join(out_dir, p),
                          f"Velocity, {which} unseen recording ({name}): real vs simulated, whole recording")
            res["plots"].append(p)
        typical = picks["typical"]
        tname = os.path.splitext(os.path.basename(typical.filepath))[0]
        plot_trajectory(plt, models, typical, vehicle, os.path.join(out_dir, "trajectory_typical.png"),
                        f"Position, typical unseen recording ({tname}): velocity integrated over the whole recording")
        plot_drift(plt, res["trajectory"], os.path.join(out_dir, "drift.png"))
        plot_orientation(plt, models, typical, vehicle, os.path.join(out_dir, "orientation_typical.png"),
                         f"Orientation, typical unseen recording ({tname}): the model turning and tilting on its own")
        res["plots"] += ["trajectory_typical.png", "drift.png", "orientation_typical.png"]
        if plot_steps(plt, steps, dc.sampling_rate_hz, os.path.join(out_dir, "steps.png")):
            res["plots"].append("steps.png")
    with open(os.path.join(out_dir, "validation.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--result", required=True, help="calibration output folder (metrics.json, calibrated_parameters.yaml)")
    ap.add_argument("--data-dir", help="the logs (default: the folder the calibration used, from metrics.json)")
    ap.add_argument("--spec", default="vehicle_spec.yaml")
    ap.add_argument("--sampling-rate-hz", type=float, default=None, help="default: what the calibration used")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args(argv)
    data = args.data_dir
    if not data:
        with open(os.path.join(args.result, "metrics.json"), encoding="utf-8") as f:
            data = (json.load(f).get("reproducibility") or {}).get("data_dir")
    if not data or not os.path.isdir(data):
        print("❌ give --data-dir: the logs the calibration used")
        return 2
    r = validate(args.result, data, args.spec, args.sampling_rate_hz, plots=not args.no_plots)
    tr = r["trajectory"]
    for H in REPORT_DRIFT_S:
        i = tr["horizons_s"].index(H)
        c, n = tr["calibrated"][i], tr["no_motion"][i]
        if c["median"] is not None:
            print(f"Position drift after {H} s: calibrated {c['median']:.2f} m (median), "
                  f"distance travelled {n['median']:.2f} m", flush=True)
    o = r["orientation"]["calibrated"]
    for name in ("roll", "pitch", "yaw"):
        m = o[name][-1]["median"]
        if m is not None:
            print(f"{name.capitalize()} error after {ORIENT_REPORT_S[-1]} s on its own: {m:.1f} deg (median)", flush=True)
    print(f"Wrote {os.path.join(args.result, 'validation')} ({len(r['plots'])} plots, validation.json)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
