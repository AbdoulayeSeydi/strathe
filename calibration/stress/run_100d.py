#!/usr/bin/env python3
"""
#100 Part 4's proof: per-thruster actuator dynamics (actuator_dynamics.py, the vehicle description's
`thruster_dynamics:`). Bars (BARS, hashed) are committed before any row runs; results carry the hash.

    python stress/run_100d.py list | known | regression | all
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

Rows (2 seeds each; 3 in the plan, cut on 24 Nov before any row was scored):
  D-tau        time constants 0.08-0.22 s, a different one per thruster; wrong: each doubled
  D-slew       a 60 N/s slew limit on every thruster (and 0.1 s lag); wrong: 120 N/s
  D-deadzone   2 N dead zone on every thruster; wrong: 4 N
  D-worn       thruster 4 gives 60% of its logged thrust; wrong: thruster 1 given as the worn one
  R-wrench-only  (one run) a vehicle without thruster_dynamics is today's model: the tank calibrated with
               main's code and this branch's, the same values, nothing per-thruster claimed, ArenaCore the
               same. Added 21 Nov; its bars (REGRESSION_BARS, own hash) committed before it ran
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
SEEDS = (1, 2)   # 3 until 24 Nov: the user cut it to the first two before any score was seen (not in the bars' hash)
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
REGRESSION_BARS = {   # R-wrench-only, added 21 Nov before it ran: its own hash
    "same_values_max_relative": 1e-9,   # every calibrated value, main's code against this branch's
    "same_arena_max": 1e-12,            # ArenaCore (the fleet and escort sims) on the shared lag: every state, 400 steps
}
REGRESSION_HASH = hashlib.sha256(json.dumps(REGRESSION_BARS, sort_keys=True).encode()).hexdigest()[:12]
TANK = os.path.expanduser("~/strathe_sensor_data/real/rV")
TANK_FILES = ("odom-12-01-2024-run1.csv", "odom-12-01-2024-run2.csv", "odom-12-01-2024-run3.csv",
              "odom-14-02-2024-run1.csv")   # 3 to fit, the last held out
TANK_NFEV = 20
ARENA_PROBE = """
import json, sys
from dataclasses import replace
import numpy as np
from arena_core import ArenaCore
from dynamics_model import SimulationConfig
from optimizer import initial_parameters, load_vehicle_spec
spec = load_vehicle_spec("vehicle_spec.yaml")
core = ArenaCore(replace(initial_parameters(spec), thruster_time_constant_s=0.15), spec.vehicle, SimulationConfig(dt=0.1))
core.reset()
rng = np.random.default_rng(100)
out = []
for _ in range(400):
    s = core.step(rng.normal(0.0, [20, 20, 20, 2, 2, 2]))
    out.append([*s.nu, *s.position, *s.orientation.as_quat()])
json.dump(out, open(sys.argv[1], "w"))
"""
FITS_ONLY = False


def all_rows() -> set:
    return set(CASES) | {"R-wrench-only"}


def wrench_only() -> bool:
    """R-wrench-only: a vehicle without a thruster_dynamics block is today's model. The tank (wrench-only logs, the
    shared lag) calibrated with main's code and with this branch's (stress/main_baseline_100.py), the same values;
    nothing per-thruster in its metrics or report; and ArenaCore on the shared lag stepping the same states."""
    import subprocess
    import main_baseline_100 as MB
    t0 = time.time()
    root = os.path.join(WORK, "regression")
    data = MB.linked_data(os.path.join(root, "tank-data"), [os.path.join(TANK, f) for f in TANK_FILES])
    r = MB.pair("tank", WORK, data, S.SPEC_BLUEROV2, ("14-02-2024",), TANK_NFEV, ["--sensors", "velocity"])
    claimed = []
    for name in ("metrics.json", "calibration_report.md", "calibration_report.html"):
        path = os.path.join(r["branch"]["dir"], name)
        if os.path.exists(path):
            text = open(path, encoding="utf-8").read().lower()
            claimed += [f"{name}: {w}" for w in ("thruster_dynamics", "per-thruster") if w in text]
    probe = os.path.join(root, "arena_probe.py")
    open(probe, "w").write(ARENA_PROBE)
    states = {}
    main_cal, _ = MB.main_tree()
    for who, cal in (("main", main_cal), ("branch", CAL)):
        dest = os.path.join(root, f"arena-{who}.json")
        subprocess.run([sys.executable, probe, dest], cwd=cal, check=True, env={**os.environ, "PYTHONPATH": cal})
        states[who] = np.array(json.load(open(dest)))
    arena = float(np.abs(states["main"] - states["branch"]).max())
    ok = (r["main"]["exit"] == 0 and r["branch"]["exit"] == 0 and not r["names_in_one_only"]
          and r["largest_relative_difference"] <= REGRESSION_BARS["same_values_max_relative"]
          and not claimed and arena <= REGRESSION_BARS["same_arena_max"])
    return record(F, "R-wrench-only", "regression", "tank", "no thruster_dynamics: main's code against this branch's",
                  data, {"bars": REGRESSION_HASH, **r, "per_thruster_claimed": claimed, "arena_largest_difference": arena},
                  f"values within {REGRESSION_BARS['same_values_max_relative']:g}, nothing per-thruster claimed, "
                  f"ArenaCore within {REGRESSION_BARS['same_arena_max']:g}", ok, time.time() - t0)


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
    picked = [r for r in sys.argv[2:] if r != "R-wrench-only"]
    if cmd in ("known", "all") and (picked or len(sys.argv) < 3):
        known(picked or None)
    if cmd in ("regression", "all") and (len(sys.argv) < 3 or "R-wrench-only" in sys.argv[2:]):
        wrench_only()
    sys.exit(0)
