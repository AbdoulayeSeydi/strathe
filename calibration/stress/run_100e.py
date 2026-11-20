#!/usr/bin/env python3
"""
#100 Part 5's proof: restoring forces (dynamics_model.righting_weight, `hydrostatics: restoring: exact`). Bars (BARS,
hashed) are committed before any row runs; results carry the hash.

    python stress/run_100e.py list | all

Part 0 cut Part 5 down: a lateral CG offset improved DFKI's objective by 0.03-0.19% and the tank's by nothing, so no
fitted y offset. What's left is the exact righting moment, and checking every sign.

Rows:
  H-signs      roll, pitch, a CG ahead or behind, floating and sinking: each against its hand-derived direction and the
               small-angle moment, in both modes
  H-copies     the two restoring functions, fast_dynamics and both acceleration paths agree, random states, both modes
  H-default    simplified is today's model to the bit; neutral buoyancy makes the two modes the same
  H-absorbed   a fitted offset absorbs the difference: today's model with offset x B / W is the exact one
  H-real-*     the tank, DFKI, KTH and URI: how much exact mode would change their fitted righting moment,
               |net_buoyancy_z| / W, from #100 Part 1's real-vehicle fits (seed 7). The decision rule: exact stays
               opt-in unless a real vehicle's change is over 2%
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path[:0] = [HERE, CAL]
os.chdir(CAL)

from common import record   # noqa: E402

F = "100e"
BARS = {
    "copies_agree_max": 1e-9,          # largest difference between any two copies, m/s^2 or rad/s^2
    "default_bit_identical": True,
    "absorbed_max": 1e-12,
    "real_change_opt_in_max": 0.02,    # every real vehicle under this: exact stays opt-in
}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
REAL_FITS = {   # #100 Part 1's real-vehicle fits (stress/run_100a.py), and each vehicle's description
    "H-real-tank": ("~/strathe_sensor_data/r100a/fits/R-tank-seed7", "vehicle_spec.yaml"),
    "H-real-dfki": ("~/strathe_sensor_data/r100a/fits/R-dfki-seed7", "vehicle_spec.yaml"),
    "H-real-kth": ("~/strathe_sensor_data/r100a/fits/R-kth-seed7", "vehicle_spec.yaml"),
    "H-real-uri": ("~/strathe_sensor_data/r100a/fits/R-uri-seed7", "~/strathe_uri_lab_v2/data/alpha_rise_spec.yaml"),
}


def all_rows() -> set:
    return {"H-signs", "H-copies", "H-default", "H-absorbed", *REAL_FITS}


def _setup():
    from dataclasses import replace
    from optimizer import initial_parameters, load_vehicle_spec
    spec = load_vehicle_spec("vehicle_spec.yaml")
    p = replace(initial_parameters(spec), cg_cb_offset_z=0.02, cg_cb_offset_x=0.0, net_buoyancy_z=0.0,
                thruster_time_constant_s=0.0)
    return spec.vehicle, p


def _acc(p, vehicle, roll=0.0, pitch=0.0):
    from dynamics_model import compute_acceleration
    return np.asarray(compute_acceleration(p, vehicle, np.zeros(6), np.zeros(6), roll, pitch)[0])


def signs() -> dict:
    from dataclasses import replace
    V, P0 = _setup()
    checks = {}
    for mode in ("simplified", "exact"):
        veh = replace(V, restoring=mode)
        checks[f"{mode}: upright and neutral, still"] = bool(np.allclose(_acc(P0, veh), 0.0, atol=1e-12))
        up, down = _acc(replace(P0, net_buoyancy_z=2.0), veh), _acc(replace(P0, net_buoyancy_z=-2.0), veh)
        checks[f"{mode}: floats up, sinks down (FRD)"] = bool(up[2] < 0 < down[2])
        for roll, pitch, axis in ((0.1, 0, 3), (-0.1, 0, 3), (0, 0.1, 4), (0, -0.1, 4)):
            a = _acc(P0, veh, roll, pitch)
            ang = roll or pitch
            inertia = P0.Ieff_roll if axis == 3 else P0.Ieff_pitch
            want = -P0.cg_cb_offset_z * V.mass_kg * 9.81 * math.sin(ang) / inertia
            checks[f"{mode}: {'roll' if axis == 3 else 'pitch'} {ang:+} rights itself"] = bool(
                np.sign(a[axis]) == -np.sign(ang) and abs(a[axis] / want - 1) < 0.02)
        checks[f"{mode}: CG above CB falls over"] = bool(_acc(replace(P0, cg_cb_offset_z=-0.02), veh, 0.1, 0)[3] > 0)
        for xg in (0.01, -0.01):
            checks[f"{mode}: CG {'ahead' if xg > 0 else 'behind'}: nose {'down' if xg > 0 else 'up'}"] = bool(
                np.sign(_acc(replace(P0, cg_cb_offset_x=xg), veh)[4]) == -np.sign(xg))
    return checks


def copies() -> float:
    from dataclasses import replace
    from scipy.spatial.transform import Rotation
    from dynamics_model import (_restoring_forces, _restoring_forces_from_rotation_matrix, compute_acceleration,
                                compute_acceleration_from_rotation_matrix)
    from fast_dynamics import FastDynamics
    V, P0 = _setup()
    rng = np.random.default_rng(100)
    worst = 0.0
    for mode in ("simplified", "exact"):
        veh = replace(V, restoring=mode)
        for _ in range(200):
            p = replace(P0, net_buoyancy_z=rng.uniform(-8, 8), cg_cb_offset_z=rng.uniform(-0.05, 0.05),
                        cg_cb_offset_x=rng.uniform(-0.02, 0.02))
            roll, pitch, yaw = rng.uniform(-1.4, 1.4), rng.uniform(-1.4, 1.4), rng.uniform(-3, 3)
            R = Rotation.from_euler("xyz", [roll, pitch, yaw]).as_matrix()
            a = _restoring_forces(roll, pitch, V.mass_kg, p.net_buoyancy_z, p.cg_cb_offset_z,
                                  cg_cb_offset_x=p.cg_cb_offset_x, restoring=mode)
            b = _restoring_forces_from_rotation_matrix(R, V.mass_kg, p.net_buoyancy_z, p.cg_cb_offset_z,
                                                       cg_cb_offset_x=p.cg_cb_offset_x, restoring=mode)
            v, tau = rng.normal(0, 0.3, 6), rng.normal(0, 5, 6)
            ref = compute_acceleration(p, veh, v, tau, roll, pitch)[0]
            fast = FastDynamics(p, veh).acceleration_trig(list(v), list(tau), math.sin(roll), math.cos(roll),
                                                         math.sin(pitch), math.cos(pitch))
            rot = compute_acceleration_from_rotation_matrix(p, veh, v, tau, R)[0]
            worst = max(worst, float(np.abs(a - b).max()), float(np.abs(ref - np.asarray(fast)).max()),
                        float(np.abs(ref - rot).max()))
    return worst


def main(only=None) -> int:
    from dataclasses import replace
    from dynamics_model import _restoring_forces, righting_weight
    want = lambda r: not only or r in only   # noqa: E731
    if want("H-signs"):
        t0 = time.time()
        c = signs()
        record(F, "H-signs", "restoring", "both modes", "every sign against its hand-derived direction", "unit physics",
               {"bars": BARS_HASH, "checks": c}, "all right", all(c.values()), time.time() - t0)
    if want("H-copies"):
        t0 = time.time()
        w = copies()
        record(F, "H-copies", "restoring", "both modes", "every copy, 400 random states", "unit physics",
               {"bars": BARS_HASH, "worst_difference": w}, f"<= {BARS['copies_agree_max']}",
               w <= BARS["copies_agree_max"], time.time() - t0)
    V, P0 = _setup()
    if want("H-default"):
        rng = np.random.default_rng(1)
        same = True
        for _ in range(200):
            nb, zg, xg, r, q = rng.uniform(-8, 8), rng.uniform(-.05, .05), rng.uniform(-.02, .02), *rng.uniform(-1, 1, 2)
            a = _restoring_forces(r, q, V.mass_kg, nb, zg, cg_cb_offset_x=xg)
            b = _restoring_forces(r, q, V.mass_kg, nb, zg, cg_cb_offset_x=xg, restoring="simplified")
            same &= bool(np.array_equal(a, b))
        neutral = righting_weight(V.mass_kg, 0.0, "exact") == righting_weight(V.mass_kg, 0.0)
        record(F, "H-default", "restoring", "simplified", "the default is today's model", "unit physics",
               {"bars": BARS_HASH, "bit_identical": same, "neutral_same": neutral}, "bit-identical; neutral the same",
               same and neutral)
    if want("H-absorbed"):
        W = V.mass_kg * 9.81
        worst = 0.0
        for nb in (-8.0, -1.0, 1.0, 8.0):
            p = replace(P0, net_buoyancy_z=nb)
            moved = replace(p, cg_cb_offset_z=p.cg_cb_offset_z * (W + nb) / W)
            worst = max(worst, float(np.abs(_acc(moved, V, 0.3, 0.2) - _acc(p, replace(V, restoring="exact"), 0.3, 0.2)).max()))
        record(F, "H-absorbed", "restoring", "fitted offset", "today's model, offset x B / W, is the exact one",
               "unit physics", {"bars": BARS_HASH, "worst_difference": worst}, f"<= {BARS['absorbed_max']}",
               worst <= BARS["absorbed_max"])
    import yaml
    from optimizer import load_vehicle_spec
    for row, (fit, spec) in REAL_FITS.items():
        if not want(row):
            continue
        path = os.path.join(os.path.expanduser(fit), "calibrated_parameters.yaml")
        if not os.path.exists(path):
            record(F, row, "real vehicle", row[7:], "its #100 Part 1 fit", fit, {"bars": BARS_HASH, "missing": True},
                   "the fit", False)
            continue
        p = yaml.safe_load(open(path))["parameters"]
        m = load_vehicle_spec(os.path.expanduser(spec)).vehicle.mass_kg
        change = abs(float(p["net_buoyancy_z"])) / (m * 9.81)
        record(F, row, "real vehicle", row[7:], "how much exact mode would change its fitted righting moment", fit,
               {"bars": BARS_HASH, "net_buoyancy_z_n": float(p["net_buoyancy_z"]), "weight_n": m * 9.81,
                "change": change, "cg_cb_offset_z": float(p["cg_cb_offset_z"])},
               f"< {BARS['real_change_opt_in_max']:.0%}: exact stays opt-in", change < BARS["real_change_opt_in_max"])
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        print("\n".join(sorted(all_rows())))
        sys.exit(0)
    if cmd == "all":
        main(sys.argv[2:] or None)
    sys.exit(0)
