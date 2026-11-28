"""Proof of the propeller reaction torque in roll (CalibrationParameters.thrust_roll_arm; triage 28 Nov,
~/strathe_triage/TRIAGE.md E4). Bars committed before any of these fits ran.

Why: URI's ALPHA RISE logs a roll torque of exactly 0 (its four thrusters sit on the centreline) while it heels
0.08-0.11 deg per newton of surge thrust, one sign on both days (a check of the logged inputs on both recordings; no fit
was scored). Roll inertia then landed anywhere from 0.04 to 3.3 across descriptions of the same day (#95).

Disclosure: URI has two recordings, and #100 keeps 27-03-2026 as its final-evaluation day (partitions_100.json). These
rows use both, each way round; they are outside #100 and change none of its rows.

Rows (URI's DVL logs, ~/strathe_sensor_data/real/uri_v; the hand-written description; seed 7; #100's real-row flags):
  RT-<split>-with     thrust_roll_arm free in [-0.05, 0.05] m
  RT-<split>-without  the same description without it (today's model), on today's code
  split pondout: 27-03-2026 held out; bayout: 05-12-2025 held out
Pre-registered bars, all three on both splits:
  roll's held-out skill (calibrated_heldout_full_replay) at least 0.05 higher with than without;
  mean held-out skill no worse with than without by more than 0.01;
  the fitted arm has the same sign on both splits.
Run from calibration/: python3 stress/run_roll.py [fits|score]"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import PY, record  # noqa: E402

F = "roll"
WORK = os.path.expanduser("~/strathe_triage/r_roll")
DATA = os.path.expanduser("~/strathe_sensor_data/real/uri_v")
SPEC = os.path.expanduser("~/strathe_uri_lab_v2/data/alpha_rise_spec.yaml")
SPLITS = {"pondout": "27-03-2026", "bayout": "05-12-2025"}
ARM_BOUNDS = [-0.05, 0.05]
BARS = {"roll_gain_min": 0.05, "mean_loss_max": 0.01, "same_sign": True, "arm_bounds": ARM_BOUNDS, "seed": 7,
        "flags": "--max-nfev 80 --seed 7 --workers 3 --skip-identifiability --unseen hold --sensors velocity"}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
CAL = os.path.dirname(HERE)


def _spec(with_arm: bool) -> str:
    raw = yaml.safe_load(open(SPEC, encoding="utf-8"))
    if with_arm:
        raw["calibration_targets"]["propeller_torque"] = {"thrust_roll_arm": {
            "unit": "m", "initial_guess": 0.0, "bounds": list(ARM_BOUNDS),
            "bounds_rationale": "a stern propeller's Q/T = (KQ/KT) D: a few cm at most for a 0.1-0.2 m propeller",
            "source": "triage E4", "confidence": "assumed"}}
    path = os.path.join(WORK, "specs", f"alpha_rise{'_arm' if with_arm else ''}.yaml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False))
    return path


def fits() -> None:
    for split, held in SPLITS.items():
        for tag, arm in (("with", True), ("without", False)):
            out = os.path.join(WORK, "fits", f"RT-{split}-{tag}")
            if os.path.exists(os.path.join(out, "metrics.json")):
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out + ".log", "w", encoding="utf-8") as f:
                subprocess.run([PY, "strathe_cli.py", "calibrate", "--data", DATA, "--spec", _spec(arm), "--out", out,
                                "--name", os.path.basename(out), *BARS["flags"].split(), "--heldout-dates", held],
                               cwd=CAL, stdout=f, stderr=subprocess.STDOUT)


def score() -> int:
    got = {}
    for split in SPLITS:
        for tag in ("with", "without"):
            out = os.path.join(WORK, "fits", f"RT-{split}-{tag}")
            m = json.load(open(os.path.join(out, "metrics.json")))
            p = yaml.safe_load(open(os.path.join(out, "calibrated_parameters.yaml")))["parameters"]
            sk = m["skill_vs_zero"]["calibrated_heldout_full_replay"]
            got[(split, tag)] = {"skill": [round(float(x), 4) for x in sk], "mean": round(sum(sk) / len(sk), 4),
                                 "arm": float(p.get("thrust_roll_arm", 0.0)), "Ieff_roll": float(p["Ieff_roll"]),
                                 "converged": (m.get("optimizer") or {}).get("converged")}
    signs = {(got[(s, "with")]["arm"] > 0) for s in SPLITS}
    ok_all = True
    for split in SPLITS:
        w, wo = got[(split, "with")], got[(split, "without")]
        gain, loss = w["skill"][3] - wo["skill"][3], wo["mean"] - w["mean"]
        ok = gain >= BARS["roll_gain_min"] and loss <= BARS["mean_loss_max"] and len(signs) == 1
        ok_all &= ok
        record(F, f"RT-{split}", "thrust_roll_arm", f"{w['arm']:+.4f}", "a propeller's reaction torque in roll, fitted",
               f"URI ALPHA RISE, {SPLITS[split]} held out", {"bars": BARS_HASH, "with": w, "without": wo,
                                                             "roll_gain": round(gain, 4), "mean_loss": round(loss, 4)},
               f"roll skill +{BARS['roll_gain_min']} or more; mean no worse than {BARS['mean_loss_max']}; same sign on both splits",
               ok, 0.0)
    return 0 if ok_all else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["score"]:
        sys.exit(score())
    fits()
