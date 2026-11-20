#!/usr/bin/env python3
"""
#100 Part 4's proof: per-thruster actuator dynamics (actuator_dynamics.py, the vehicle description's
`thruster_dynamics:`). Bars (BARS, hashed) are committed before any row runs; results carry the hash.

    python stress/run_100d.py list | known | all
    python stress/run_100d.py fits known [rows]     # only the calibrations

Known truth: stress/synthetic_100.interior_truth, its 8 thrusters each with their own dynamics (synthetic_96
thruster_dynamics), driven by the reference BlueROV2's logged thrust1..8; DVL 0.02 m/s and gyro 0.003 rad/s noise;
4 recordings of 14 Feb from the #100 final-evaluation partition, 19-02-2024-run1 held out and scored (as #100a).
Each case is fitted three ways, same data, seed and budget:
  left out    today's fit: no thruster_dynamics, the shared lag (thruster_time_constant_s) fitted
  right       the truth's own thruster_dynamics given
  wrong       given, but wrong (each case says how)
Scored on the held-out recording against the truth's hidden velocity (synthetic_96.truth_skill, 3 s windows), and
on how far the hull values ended from the truth (median share of their range).

Rows (3 seeds each):
  D-tau        time constants 0.08-0.22 s, a different one per thruster; wrong: each doubled
  D-slew       a 60 N/s slew limit on every thruster (and 0.1 s lag); wrong: 120 N/s
  D-deadzone   2 N dead zone on every thruster; wrong: 4 N
  D-worn       thruster 4 gives 60% of its logged thrust; wrong: thruster 1 given as the worn one
No real-vehicle row: there is no bench test of the tank's thrusters (LIMITS.md).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

import numpy as np
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path[:0] = [HERE, CAL]
os.chdir(CAL)

import run_96 as R          # noqa: E402
import synthetic_96 as S    # noqa: E402
import synthetic_100 as T    # noqa: E402
from common import record   # noqa: E402

F = "100d"
WORK = os.path.expanduser("~/strathe_sensor_data/r100d")
NOISE = {"dvl": {"noise": 0.02}, "gyro": {"noise": 0.003}}
HELD = ("19-02-2024",)
HELD_FILE = "odom-19-02-2024-run1.csv"
SEEDS = (1, 2, 3)
BASE = {"thrusters": {"preset": "bluerov2_heavy", "frame": "reference"},
        "columns": [f"thrust{i}" for i in range(1, 9)]}
TAU = [0.08, 0.12, 0.16, 0.20, 0.10, 0.14, 0.18, 0.22]
CASES = {   # row: (truth's dynamics, the wrong ones)
    "D-tau": ({"time_constant_s": TAU}, {"time_constant_s": [2 * t for t in TAU]}),
    "D-slew": ({"time_constant_s": 0.1, "slew_n_per_s": 60.0}, {"time_constant_s": 0.1, "slew_n_per_s": 120.0}),
    "D-deadzone": ({"dead_zone_n": 2.0}, {"dead_zone_n": 4.0}),
    "D-worn": ({"scale": [1, 1, 1, 0.6, 1, 1, 1, 1]}, {"scale": [0.6, 1, 1, 1, 1, 1, 1, 1]}),
}
VARIANTS = ("left_out", "right", "wrong")

BARS = {
    "right_vs_left_out_min": -0.002,   # every seed: held-out mean skill given right - left out (not worse)
    "right_skill_min": 0.95,           # given right: held-out mean skill, every seed. Set from the truth's own values
                                       # on 2 calibration-partition recordings (12 Jan, seed 1), before any fit: given
                                       # right they score 1.000; left out 0.73-0.95, wrong 0.61-0.96 (m4/bar_check)
}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
FITS_ONLY = False


def all_rows() -> set:
    return set(CASES)


def _sources(n: int) -> list:
    parts = json.load(open(os.path.join(HERE, "partitions_100.json")))["reference"]["final_evaluation"]
    key = lambda f: (f.split("-")[1], int(f.split("run")[1].split(".")[0]))   # noqa: E731
    feb14 = sorted([f for f in parts if "14-02-2024" in f], key=key)
    return [os.path.join(S.REFERENCE, f) for f in feb14[:n] + [HELD_FILE]]


def _spec(tag: str, dyn) -> str:
    raw = yaml.safe_load(open(S.SPEC_BLUEROV2, encoding="utf-8"))
    if dyn is not None:
        raw["thruster_dynamics"] = {**BASE, **dyn, "source": f"#100d proof: {tag}"}
    path = os.path.join(WORK, "specs", f"{tag}.yaml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    yaml.safe_dump(raw, open(path, "w", encoding="utf-8"), sort_keys=False)
    return path


def _case(row: str, seed: int) -> dict:
    """Each variant's held-out skill and hull error, fitting what isn't there yet."""
    truth_dyn, wrong_dyn = CASES[row]
    tag = f"{row[2:]}-s{seed}"
    root = os.path.join(WORK, "data", tag)
    truth_path = T.write_truth(seed, os.path.join(WORK, "truths"))
    if not os.path.exists(os.path.join(root, "truth")):
        S.truth_dataset(root, _sources(4), truth_path=truth_path,
                        sensors={**NOISE, "thruster_dynamics": {**BASE, **truth_dyn}}, seed=seed)
    out = {}
    for v, dyn in (("left_out", None), ("right", truth_dyn), ("wrong", wrong_dyn)):
        spec = _spec(f"{tag}-{v}", dyn)
        fit = os.path.join(WORK, "fits", f"{tag}-{v}")
        if not os.path.exists(os.path.join(fit, "calibrated_parameters.yaml")):
            R._calibrate(os.path.join(root, "data"), fit, ["--sensors", "velocity"], nfev=80, spec=spec, held=HELD)
        if FITS_ONLY:
            continue
        if not os.path.exists(os.path.join(fit, "calibrated_parameters.yaml")):
            out[v] = {"failed": True}
            continue
        p = S.load_params(os.path.join(fit, "calibrated_parameters.yaml"))
        sk = S.truth_skill(p, spec, os.path.join(root, "data"), os.path.join(root, "truth"), [HELD_FILE])
        hull = {k: e for k, e in S.range_error(p, T.interior_truth(seed)).items() if k != "thruster_time_constant_s"}
        out[v] = {"mean_skill": sk["mean_skill"], "skill": sk["skill"],
                  "hull_error_median": round(float(np.median(list(hull.values()))), 4),
                  "shared_lag_s": round(float(p.thruster_time_constant_s), 4)}
    return out


def known(only=None) -> int:
    for row in CASES:
        if only and row not in only:
            continue
        t0 = time.time()
        by_seed = {s: _case(row, s) for s in SEEDS}
        if FITS_ONLY:
            continue
        ok = True
        for s, r in by_seed.items():
            if any(r[v].get("failed") for v in VARIANTS):
                ok = False
                continue
            ok &= r["right"]["mean_skill"] - r["left_out"]["mean_skill"] >= BARS["right_vs_left_out_min"]
            ok &= r["right"]["mean_skill"] >= BARS["right_skill_min"]
        record(F, row, "thruster dynamics", "left out / right / wrong", f"{len(SEEDS)} seeds, 4 recordings",
               "interior known truth with per-thruster dynamics, final-evaluation recordings",
               {"bars": BARS_HASH, "by_seed": by_seed},
               f"given right: held-out skill >= left out {BARS['right_vs_left_out_min']:+} and >= "
               f"{BARS['right_skill_min']}, every seed (wrong: cost measured)", ok, time.time() - t0)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        print("\n".join(sorted(all_rows())))
        sys.exit(0)
    os.makedirs(WORK, exist_ok=True)
    if cmd == "fits":
        FITS_ONLY = True
        record = lambda *a, **k: None   # noqa: E731
        known(sys.argv[3:] or None)
        sys.exit(0)
    if cmd in ("known", "all"):
        known(sys.argv[2:] or None)
    sys.exit(0)
