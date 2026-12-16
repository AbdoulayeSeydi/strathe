"""
stress/tether_truth.py -- does accounting for a tether recover a vehicle's own drag, when the truth is known?

    python stress/tether_truth.py make <out>      # simulate the logs (8 tethered recordings, 4 free) and write the specs
    python stress/tether_truth.py score <out>     # after `strathe calibrate` ran on each spec

No public logs of a second tethered vehicle with a known pull or anchor were found, so this stands in for one: three
vehicles that are nothing like each other, a box-frame ROV (11.5 kg), a torpedo AUV the size of URI's ALPHA RISE (33 kg,
1.5 m) and a work-class ROV (150 kg), flown by Strathe's own simulator on a cable that runs out. It shows the method isn't tied to one
vehicle; it can't show the cable model is right for another lab's cable (TETHER.md).

Each vehicle is calibrated from the tethered recordings four ways and judged on the free ones:
    none       the tether ignored
    tension    a load cell's reading at the anchor (tether: tension_column)
    length     no tension: the cable model, length known (tether: cable)
    positions  no tension, length and give unknown: both read from the thrust while taut (length_m: from_positions)
"""
from __future__ import annotations

import glob
import json
import os
import sys

import numpy as np
import pandas as pd
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path.insert(0, CAL)

VEHICLES = {"rov": dict(mass=11.5, length=0.457, width=0.575, height=0.254, push=45.0, attach=(-0.20, 0.0, 0.0)),
            "auv": dict(mass=33.0, length=1.5, diameter=0.254, push=70.0, attach=(-0.70, 0.0, 0.0)),
            "work": dict(mass=150.0, length=1.5, width=0.9, height=0.8, push=350.0, attach=(0.0, 0.0, -0.4))}
ANCHOR, LENGTH, HOLD_N_PER_M = (0.0, 0.0, -3.0), 5.0, 100.0       # what holds it gives in proportion to the pull
WAYS = ("none", "tension", "length", "positions")


def make(out: str) -> None:
    from scipy.spatial.transform import Rotation
    from dynamics_model import SimulationConfig
    from fast_dynamics import FastCore
    from optimizer import initial_parameters, load_vehicle_spec
    from tether import Tether, TetherConfig
    from vehicle_describe import main as describe
    for name, v in VEHICLES.items():
        d = os.path.join(out, name)
        os.makedirs(os.path.join(d, "logs"), exist_ok=True)
        spec = os.path.join(d, "vehicle_spec.yaml")
        hull = [a for k in ("width", "height", "diameter") if k in v for a in (f"--{k}", str(v[k]))]
        describe(["--mass", str(v["mass"]), "--length", str(v["length"]), *hull, "--out", spec])
        loaded = load_vehicle_spec(spec)
        p0 = initial_parameters(loaded)
        # the truth: the description's starting values moved off them by a factor the fit doesn't know
        rng = np.random.default_rng(7)
        import dataclasses
        names = [n for n in ("Xu", "Yv", "Zw", "Kp", "Mq", "Nr", "Xuu", "Yvv", "Zww", "Kpp", "Mqq", "Nrr", "Xu_dot",
                             "Yv_dot", "Zw_dot", "Ieff_yaw")]
        lim = {n: loaded.flat_calibration_targets[n]["bounds"] for n in names}
        truth = dataclasses.replace(p0, **{n: float(np.clip(getattr(p0, n) * rng.uniform(0.7, 1.4),
                                                            *(np.array(lim[n]) * 0.98))) for n in names})
        json.dump(dataclasses.asdict(truth), open(os.path.join(d, "truth.json"), "w"), indent=1)
        for i in range(12):
            tethered = i < 8
            rr = np.random.default_rng(100 + i)
            core = FastCore(truth, loaded.vehicle, SimulationConfig(dt=0.1, physics_dt=0.005))
            if tethered:
                core.tether = Tether(TetherConfig(ANCHOR, LENGTH, attach_m=v["attach"],
                                                  anchor_stiffness_n_per_m=HOLD_N_PER_M * v["push"] / 45.0))
            core.reset(position=np.array([2.0, 0.0, 1.0]))
            rows, goal, n = [], np.zeros(3), 1800
            for k in range(n):
                if k % 80 == 0:   # a pilot sending it about, often further than the cable goes
                    a, far = rr.uniform(0, 2 * np.pi), rr.uniform(4, 12)
                    goal = np.array([far * np.cos(a), far * np.sin(a), rr.uniform(0.0, 3.0)])
                    push = rr.uniform(0.4, 1.0) * v["push"]
                R = np.array(core.R)
                e = R.T @ (goal - np.array(core.pos))
                nu = np.array(core.nu)
                g = v["push"] / 45.0
                F = np.clip(g * (12 * e - 6 * nu[:3]), -push, push)
                yaw = np.arctan2(e[1], e[0])
                M = g * np.array([-0.5 * nu[3], -0.5 * nu[4], np.clip(3 * yaw - 2 * nu[5], -8, 8)])
                tau = np.concatenate([F, M])
                q = Rotation.from_matrix(R).as_quat()
                T = core.tether.anchor_tension_n if tethered else 0.0
                rows.append([0.1 * k, *np.array(core.pos) + rr.normal(0, 0.01, 3), *nu[:3] + rr.normal(0, 0.01, 3),
                             *nu[3:] + rr.normal(0, 0.005, 3), *q, *tau, T + rr.normal(0, 0.3)])
                core.step(tau)
            cols = ["t", "x", "y", "z", "u", "v", "w", "p", "q", "r", "qx", "qy", "qz", "qw", "Fx", "Fy", "Fz", "Tx",
                    "Ty", "Tz", "tension"]
            day = "2025-03-01_tethered" if tethered else "2025-03-02_free"
            df = pd.DataFrame(rows, columns=cols)
            df.to_csv(os.path.join(d, "logs", f"{day}_{i:02d}.csv"), index=False)
            print(f"{name} {day} {i}: above 5 N {np.mean(df.tension > 5):.0%}, 95th percentile {df.tension.quantile(.95):.0f} N")
        tie = {"files": "_tethered_", "position": {"x": "x", "y": "y", "z": "z"}, "anchor_m": list(ANCHOR),
               "attach_m": list(v["attach"])}
        cable = {"anchor_stiffness_n_per_m": HOLD_N_PER_M * v["push"] / 45.0}
        block = {"none": None, "tension": {**tie, "tension_column": "tension"},
                 "length": {**tie, "cable": {"length_m": LENGTH, **cable}},
                 "positions": {**tie, "cable": {"length_m": "from_positions"}}}
        for way in WAYS:
            s = {"vehicle": f"{name}_{way}", "source": {"files": "logs/*.csv"}, "time": {"column": "t", "unit": "s"},
                 "resample_hz": 10, "session_date": {"from": "filename", "pattern": "(\\d{4}-\\d{2}-\\d{2})",
                                                     "format": "%Y-%m-%d"},
                 "body_velocity": {"columns": {c: c for c in "uvwpqr"}},
                 "orientation": {"quaternion": {"x": "qx", "y": "qy", "z": "qz", "w": "qw"}},
                 "wrench": {"columns": {c: c for c in ("Fx", "Fy", "Fz", "Tx", "Ty", "Tz")}}}
            if block[way]:
                s["tether"] = block[way]
            yaml.safe_dump(s, open(os.path.join(d, f"ingest_{way}.yaml"), "w"), sort_keys=False)


def drag_at(p: dict, axis: int, speed: float) -> float:
    lin, quad = (("Xu", "Xuu"), ("Yv", "Yvv"), ("Zw", "Zww"))[axis]
    return -(p[lin] + p[quad] * speed) * speed


def score(out: str) -> None:
    print("| vehicle | tether | held-out skill on free runs: surge | sway | heave | yaw | drag at 0.5 m/s vs the truth: surge "
          "| sway | heave |\n|---|---|---|---|---|---|---|---|---|")
    for name in VEHICLES:
        truth = json.load(open(os.path.join(out, name, "truth.json")))
        for way in WAYS:
            for d in sorted(glob.glob(os.path.join(out, name, f"fit_{way}*"))):
                if not os.path.isdir(d):      # its log
                    continue
                if not os.path.exists(os.path.join(d, "metrics.json")):
                    print(f"| {name} | {way} | not finished |")
                    continue
                sk = json.load(open(os.path.join(d, "metrics.json")))["skill_vs_zero"]["calibrated_heldout_full_replay"]
                p = yaml.safe_load(open(os.path.join(d, "calibrated_parameters.yaml")))["parameters"]
                e = [drag_at(p, a, 0.5) / drag_at(truth, a, 0.5) - 1 for a in range(3)]
                print(f"| {name} | {way} | " + " | ".join(f"{sk[a]:+.3f}" for a in (0, 1, 2, 5)) + " | "
                      + " | ".join(f"{x:+.0%}" for x in e) + " |")


if __name__ == "__main__":
    {"make": make, "score": score}[sys.argv[1]](sys.argv[2])
