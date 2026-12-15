#!/usr/bin/env python3
"""
check_tether_gain.py -- before any fit: is add_tether_force.py's tether pull the force the vehicle feels?

    python check_tether_gain.py <folder add_tether_force.py wrote> [calibrated_parameters.yaml]

For each sample of the tethered runs, the force the model can't explain is
    residual = M (measured acceleration - the model's acceleration from the thrusters alone)
using a calibration that never saw a taut tether (default: the #63 calibration, trained on the slack stretches
only). If the estimated pull is right, regressing each body axis's residual on its pull gives a slope near 1, and the
pull explains a good part of the residual's variance on the taut stretches. Drag terms (u, u|u| on that axis) are
regressed alongside, so a drag the calibration got wrong isn't credited to the tether.
"""
from __future__ import annotations

import glob
import os
import sys

import numpy as np
import pandas as pd
from scipy.spatial.transform import Rotation

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, CAL)

from build_two_agent_cores import load_calibrated_parameters  # noqa: E402
from fast_dynamics import FastDynamics  # noqa: E402
from optimizer import load_vehicle_spec  # noqa: E402

TAUT_N = 5.0


def body_velocity(df):
    R = Rotation.from_euler("xyz", df[["roll_rad", "pitch_rad", "yaw_rad"]].to_numpy()).as_matrix()
    lin = np.einsum("nji,nj->ni", R, df[["vel_n", "vel_e", "vel_d"]].to_numpy())
    return np.hstack([lin, df[["p_rps", "q_rps", "r_rps"]].to_numpy()])


def main(argv=None) -> int:
    args = argv or sys.argv[1:]
    folder = args[0]
    cal = args[1] if len(args) > 1 else os.path.join(CAL, "results", "pilot_dfki_tether", "calibration",
                                                     "calibrated_parameters.yaml")
    params = load_calibrated_parameters(cal, quiet=True)
    vehicle = load_vehicle_spec(os.path.join(CAL, "vehicle_spec.yaml")).vehicle
    dyn = FastDynamics(params, vehicle)
    M = np.array(dyn.M)
    rows = []
    for f in sorted(glob.glob(os.path.join(folder, "2025-01-01_*.csv"))):
        df = pd.read_csv(f)
        t = df["time_s"].to_numpy()
        v = body_velocity(df)
        a_meas = np.gradient(v, t, axis=0)
        thr = df[[f"thr_{c}" for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")]].to_numpy()
        a_mod = np.array([dyn.acceleration(v[i].tolist(), thr[i].tolist(), df["roll_rad"].iat[i], df["pitch_rad"].iat[i])
                          for i in range(len(df))])
        res = (a_meas - a_mod) @ M.T
        teth = df[["teth_Fx", "teth_Fy", "teth_Fz", "teth_Tx", "teth_Ty", "teth_Tz"]].to_numpy()
        taut = (df["tether_tension_peak_n"] > TAUT_N).to_numpy()
        rows.append(pd.DataFrame({**{f"res{k}": res[:, k] for k in range(6)},
                                  **{f"teth{k}": teth[:, k] for k in range(6)},
                                  **{f"v{k}": v[:, k] for k in range(6)}, "taut": taut,
                                  "rec": os.path.basename(f)}))
    d = pd.concat(rows, ignore_index=True).replace([np.inf, -np.inf], np.nan).dropna()
    print(f"{len(d)} samples from {d['rec'].nunique()} tethered recordings; {d['taut'].mean():.0%} taut\n")
    print("axis   | slope on the pull (95% CI) | R^2 drag only -> with pull | pull alone, taut only: corr")
    for k, ax in enumerate(("surge", "sway", "heave", "roll", "pitch", "yaw")):
        y = d[f"res{k}"].to_numpy()
        x = d[f"teth{k}"].to_numpy()
        vv = d[f"v{k}"].to_numpy()
        base = np.column_stack([np.ones_like(vv), vv, vv * np.abs(vv)])
        full = np.column_stack([x, base])
        b0, *_ = np.linalg.lstsq(base, y, rcond=None)
        b1, *_ = np.linalg.lstsq(full, y, rcond=None)
        r0 = y - base @ b0
        r1 = y - full @ b1
        r2 = lambda r: 1 - r.var() / y.var()
        # CI that allows for correlated residuals: block bootstrap by recording
        recs = d["rec"].to_numpy()
        names = np.unique(recs)
        rng = np.random.default_rng(0)
        boots = []
        for _ in range(400):
            pick = rng.choice(names, len(names))
            idx = np.concatenate([np.where(recs == n)[0] for n in pick])
            bb, *_ = np.linalg.lstsq(full[idx], y[idx], rcond=None)
            boots.append(bb[0])
        lo, hi = np.percentile(boots, [2.5, 97.5])
        tt = d["taut"].to_numpy()
        c = np.corrcoef(x[tt], y[tt])[0, 1] if tt.sum() > 10 and x[tt].std() > 0 else float("nan")
        print(f"{ax:6} | {b1[0]:+.2f} ({lo:+.2f} to {hi:+.2f})        | {r2(r0):.2f} -> {r2(r1):.2f}               "
              f"| {c:+.2f}")
    # where the pull acts: the attachment point r that best explains the leftover torques, tau = r x F, with each axis's
    # own offset and drag regressed alongside
    F = d[["teth0", "teth1", "teth2"]].to_numpy()
    z = np.zeros(len(d))
    X, Y, rec = [], [], []
    for k, cols in ((3, (z, F[:, 2], -F[:, 1])), (4, (-F[:, 2], z, F[:, 0])), (5, (F[:, 1], -F[:, 0], z))):
        v = d[f"v{k}"].to_numpy()
        own = np.zeros((len(d), 9))
        own[:, 3 * (k - 3):3 * (k - 3) + 3] = np.column_stack([np.ones_like(v), v, v * np.abs(v)])
        X.append(np.hstack([np.column_stack(cols), own]))
        Y.append(d[f"res{k}"].to_numpy())
        rec.append(d["rec"].to_numpy())
    X, Y, rec = np.vstack(X), np.concatenate(Y), np.concatenate(rec)
    r = np.linalg.lstsq(X, Y, rcond=None)[0][:3]
    names, rng, bs = np.unique(rec), np.random.default_rng(0), []
    where = {n: np.where(rec == n)[0] for n in names}
    for _ in range(200):
        i = np.concatenate([where[n] for n in rng.choice(names, len(names))])
        bs.append(np.linalg.lstsq(X[i], Y[i], rcond=None)[0][:3])
    lo, hi = np.percentile(bs, [2.5, 97.5], axis=0)
    print(f"\nattachment point from the leftover torques (m, from the layout's origin): {np.round(r, 3).tolist()} "
          f"(95% CI {np.round(lo, 3).tolist()} to {np.round(hi, 3).tolist()})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
