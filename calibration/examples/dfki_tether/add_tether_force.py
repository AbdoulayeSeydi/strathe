#!/usr/bin/env python3
"""
add_tether_force.py -- add the tether's pull, as a body-frame force (and torque), to the DFKI recordings that
prepare_dfki_tether.py wrote. The experiment of the tether-as-logged-force check: does a calibration trained on the
tethered runs, with the tether's pull given as a known force, predict the free runs as well as one that never saw a
taut tether (PROJECT_STATUS.md #63)?

    python add_tether_force.py <unzipped rov_tether_dataset_v1.2 folder> <prepared strathe_csv folder> <out folder>

What it writes: each prepared CSV again, plus
- thr_Fx..thr_Tz: the thrusters' wrench, computed exactly as ingestion does from ingest_dfki_tether.yaml (the
  layout, the T200 curve, each sample's logged battery voltage), so a calibration from these columns with no tether
  is the same as one from the PWM;
- teth_Fx..teth_Fz (N) and teth_Tx..teth_Tz (N m): the tether's pull on the vehicle, in the body frame (FRD), and its
  torque about the layout's origin from an estimated attachment point (below);
- teth_n: its size; teth_dir_seen: the fraction of the sample whose cable direction came from markers near the vehicle.

How the pull is worked out, and what is assumed:
- Size: the cable runs over a pulley on the load cell's shaft, so the cell reads the squeeze of the two cable legs, not
  the tension. The paper (Khanmeh et al., Sci Data 2025, 10.1038/s41597-025-06347-0) gives the wrap angle from the two
  components and the pulley's geometry: tension = reading / (2 sin(wrap / 2)), 0.65 to 0.82 of the reading here.
  Assumed: the tension is the same along the cable.
- Clock: the tension file's start was recovered from file times, and its clock is off the motion capture's by up to about
  1 s in some runs. CLOCK_S is each run's offset, where the measured tension best follows the cable model's
  (both halves of each run give the same offset to about 0.2 s). The free runs' tension is under 1 N: no offset applied.
- Direction: from the vehicle's origin marker to the cable's third tracked marker (M005, M010, M015 are 0.5 m apart
  along the cable, so about 1-1.5 m out), from the 250 Hz motion capture. Where those markers are missing, the last
  direction seen within HOLD_S; past that, the run's median direction while taut (counted in teth_dir_seen).
- Torque: about the layout's origin, from the attachment point extrapolated back along the cable from M005. It comes out on
  the wrong side of the vehicle, so the study doesn't use it: check_tether_gain.py regresses a better one.
"""
from __future__ import annotations

import glob
import os
import re
import sys

import numpy as np
import pandas as pd
from scipy.spatial.transform import Rotation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

from data_ingestion import _thruster_config, load_ingest_spec  # noqa: E402

HOLD_S = 1.0
TAUT_N = 5.0
ORIGIN_MARKER_BODY = np.array([0.0, 0.0, -0.15])   # ASSUMED: on top, 15 cm above the thrusters' plane (z down)
MARKER_SPACING_M = 0.5
CLOCK_S = {"5m": -0.25, "6m": 0.55, "7m": 0.05, "8m": -0.25, "9m": -0.20, "10m": 0.50, "11m": 0.10, "12m": -0.05,
           "13m": -0.95, "14m": -0.45, "15m": -1.05}


def cable_tension(fx, fy):
    """The cable's tension from the pulley load cell's two components (the paper's geometry: A, B, C in mm)."""
    F = np.hypot(fx, fy)
    wrap = 2 * np.arctan2(np.abs(fx), np.abs(fy)) + np.arctan2(160.0, 285.0) - np.arccos(54.0 / np.hypot(285.0, 160.0))
    # below 2 N the components are mostly noise, so the wrap angle isn't: a typical ratio instead
    return np.where(F > 2.0, F / (2 * np.sin(np.clip(wrap, np.radians(40), np.pi) / 2)), 0.72 * F)


def basin_to_ned(x):
    """basin frame (z up) -> the prepared files' NED-like world (x = basin x, y = -basin y, z down)."""
    x = np.asarray(x, dtype=float)
    return x * np.array([1.0, -1.0, -1.0])


def run_tether(run_dir: str):
    """250 Hz direction (unit, NED-like world, vehicle -> cable), whether it came from markers, attachment-point
    samples (world), and the 2 kHz tension."""
    q = pd.read_csv(os.path.join(run_dir, "qtm_tether.csv"))
    r = pd.read_csv(os.path.join(run_dir, "qtm_rov.csv"))
    ten = pd.read_csv(os.path.join(run_dir, "tension.csv")).sort_values("time")
    marks = sorted({c[:-2] for c in q.columns if c.endswith("_x")}, key=lambda m: int(m[1:]))
    P = np.stack([q[[m + "_x", m + "_y", m + "_z"]].to_numpy() for m in marks], 1)
    O = r[["rov_origin_x", "rov_origin_y", "rov_origin_z"]].to_numpy()
    t = q["time"].to_numpy()
    tt = ten["time"].to_numpy()
    tt = tt - CLOCK_S.get(os.path.basename(run_dir), 0.0)
    T = cable_tension(ten["Tenion_vertical_Fx"].to_numpy(), ten["Tension_horizontal_Fy"].to_numpy())
    T_at_q = np.interp(t, tt, T)
    near = np.full((len(t), 3), np.nan)
    attach = np.full((len(t), 3), np.nan)
    first3 = [i for i, m in enumerate(marks) if int(m[1:]) <= 15]
    for i in range(len(t)):
        if not np.isfinite(O[i]).all():
            continue
        idx = [j for j in first3 if np.isfinite(P[i, j]).all()]
        if not idx:
            continue
        d = P[i, idx[-1]] - O[i]
        n = np.linalg.norm(d)
        if n > 0.2:
            near[i] = d / n
        # attachment: taut, M005 and M015 both seen -> extrapolate the straight cable back from M005
        if T_at_q[i] > TAUT_N and len(idx) >= 3 and int(marks[idx[0]][1:]) == 5:
            u = P[i, idx[-1]] - P[i, idx[0]]
            L = np.linalg.norm(u)
            if L > 0.5:
                attach[i] = P[i, idx[0]] - (MARKER_SPACING_M * int(marks[idx[0]][1:]) / 5) * u / L
    seen = np.isfinite(near).all(1)
    # hold the last direction for up to HOLD_S, then the run's median taut direction
    held = near.copy()
    last, last_t = None, -np.inf
    for i in range(len(t)):
        if seen[i]:
            last, last_t = near[i], t[i]
        elif last is not None and t[i] - last_t <= HOLD_S:
            held[i] = last
    taut = T_at_q > TAUT_N
    med = np.nanmedian(near[taut & seen], axis=0) if (taut & seen).any() else np.array([0.0, 0.0, 1.0])
    med /= np.linalg.norm(med)
    fill = ~np.isfinite(held).all(1)
    held[fill] = med
    return dict(t=t, dir_ned=basin_to_ned(held), seen=seen.astype(float), origin_ned=basin_to_ned(O),
                attach_ned=basin_to_ned(attach), tt=tt, T=T)


def window_mean(t_src, x_src, t_out, half):
    x_src = np.asarray(x_src, dtype=float)
    c = np.concatenate([np.zeros((1,) + x_src.shape[1:]), np.cumsum(x_src, axis=0)])
    lo, hi = np.searchsorted(t_src, t_out - half), np.searchsorted(t_src, t_out + half)
    n = np.maximum(hi - lo, 1)
    out = (c[hi] - c[lo]) / (n[:, None] if x_src.ndim > 1 else n)
    out[hi == lo] = np.nan
    return out


def run_dir_for(src: str, name: str) -> str:
    m = re.match(r"\d{4}-\d{2}-\d{2}_(limited|unlimited)_(.+?)(_part\d+)?\.csv$", name)
    return os.path.join(src, f"{m.group(1)} cable", m.group(2))


def main(argv=None) -> int:
    src, prepared, dest = (argv or sys.argv[1:])[:3]
    os.makedirs(dest, exist_ok=True)
    spec = load_ingest_spec(os.path.join(HERE, "ingest_dfki_tether.yaml"))
    cfg = _thruster_config(spec)
    cache, attach_body = {}, []
    files = sorted(glob.glob(os.path.join(prepared, "*.csv")))
    frames = {}
    for f in files:
        name = os.path.basename(f)
        df = pd.read_csv(f)
        rd = run_dir_for(src, name)
        if rd not in cache:
            cache[rd] = run_tether(rd)
        tr = cache[rd]
        t = df["time_s"].to_numpy()
        half = np.median(np.diff(t)) / 2
        # thrusters, as ingestion computes them
        pwm = df[[f"pwm{i}" for i in range(1, 7)]].to_numpy(dtype=float)
        thr = cfg.wrench_at_voltage(pwm, np.clip(df["battery_v"].to_numpy(), 12.0, 20.0))
        # tether: T * direction at the 2 kHz tension rate, averaged over each sample
        dir_tt = np.stack([np.interp(tr["tt"], tr["t"], tr["dir_ned"][:, k]) for k in range(3)], 1)
        F_world = window_mean(tr["tt"], tr["T"][:, None] * dir_tt, t, half)
        T_n = window_mean(tr["tt"], tr["T"], t, half)
        seen = window_mean(tr["t"], tr["seen"], t, half)
        R = Rotation.from_euler("xyz", df[["roll_rad", "pitch_rad", "yaw_rad"]].to_numpy()).as_matrix()
        F_body = np.einsum("nji,nj->ni", R, np.nan_to_num(F_world))
        # attachment point in the body frame, relative to the origin marker (for the run-wide estimate)
        a = tr["attach_ned"]
        ok = np.isfinite(a).all(1) & np.isfinite(tr["origin_ned"]).all(1)
        if ok.any():
            Ra = Rotation.from_euler("xyz", np.stack([np.interp(tr["t"][ok], t, df[c]) for c in
                                                     ("roll_rad", "pitch_rad")] +
                                                    [np.interp(tr["t"][ok], t, np.unwrap(df["yaw_rad"]))], 1)).as_matrix()
            inside = (tr["t"][ok] >= t[0]) & (tr["t"][ok] <= t[-1])
            rel = np.einsum("nji,nj->ni", Ra[inside], (a[ok] - tr["origin_ned"][ok])[inside])
            attach_body.append(rel)
        frames[name] = (df, thr, F_body, T_n, seen)
    rel = np.vstack(attach_body) if attach_body else np.zeros((0, 3))
    r_att = (np.median(rel, axis=0) if len(rel) else np.zeros(3)) + ORIGIN_MARKER_BODY
    print(f"attachment, from {len(rel)} taut samples: {np.round(r_att - ORIGIN_MARKER_BODY, 3).tolist()} m from the "
          f"origin marker (IQR x {np.round(np.percentile(rel[:, 0], [25, 75]), 3).tolist() if len(rel) else '-'}, "
          f"z {np.round(np.percentile(rel[:, 2], [25, 75]), 3).tolist() if len(rel) else '-'}); "
          f"{np.round(r_att, 3).tolist()} m from the layout's origin")
    for name, (df, thr, F_body, T_n, seen) in frames.items():
        tau = np.cross(np.broadcast_to(r_att, F_body.shape), F_body)
        for k, c in enumerate(("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")):
            df[f"thr_{c}"] = thr[:, k]
        for k, c in enumerate(("Fx", "Fy", "Fz")):
            df[f"teth_{c}"] = F_body[:, k]
        for k, c in enumerate(("Tx", "Ty", "Tz")):
            df[f"teth_{c}"] = tau[:, k]
        df["teth_n"] = np.nan_to_num(T_n)
        df["cable_tension_n"] = np.nan_to_num(T_n)
        tr = cache[run_dir_for(src, name)]
        seen_o = np.isfinite(tr["origin_ned"]).all(1)
        for k, c in enumerate(("pos_n", "pos_e", "pos_d")):
            df[c] = np.interp(df["time_s"], tr["t"][seen_o], tr["origin_ned"][seen_o, k])
        df["teth_dir_seen"] = np.nan_to_num(seen)
        df.to_csv(os.path.join(dest, name), index=False)
        taut = df["tether_tension_peak_n"] > TAUT_N
        imp = df["teth_n"].to_numpy()
        cov = (imp * df["teth_dir_seen"]).sum() / max(imp.sum(), 1e-9)
        print(f"{name}: taut {taut.mean():.0%}, mean pull {imp.mean():.1f} N, "
              f"body-x pull mean {df['teth_Fx'].mean():+.1f} N, direction from markers for {cov:.0%} of the pull")
    with open(os.path.join(dest, "attachment.txt"), "w") as f:
        f.write(f"{r_att.tolist()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
