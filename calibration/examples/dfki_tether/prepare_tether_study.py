#!/usr/bin/env python3
"""
prepare_tether_study.py -- DFKI's tethered runs, calibrated with the tether ignored, measured and worked out (TETHER.md).

    python prepare_tether_study.py <folder add_tether_force.py wrote> <study folder>
    # then, for each ingest_<fit>.yaml: strathe calibrate --ingest-spec ... --heldout-dates 02-01-2025 --max-nfev 30
    python score_tether_study.py <study folder>

Every fit is judged on the same 4 free "random" recordings, which no fit trains on:

| fit       | trained on                                                      | the tether                                    |
|-----------|-----------------------------------------------------------------|-----------------------------------------------|
| ignored   | 14 tethered recordings                                          | ignored (#63's fit A)                         |
| tension   | the same                                                        | the load cell's tension, towards the pulley   |
| markers   | the same                                                        | the same tension, direction from cable markers|
| cable     | the same                                                        | no tension used: the cable model, its length read off the positions |
| dropped   | the same without the taut stretches, + free circle, serpentine  | dropped (#63's fit G)                         |
| free      | free circle and serpentine only                                 | none to ignore (#63's fit C)                  |
"""
from __future__ import annotations

import glob
import os
import sys

import pandas as pd
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
PULLEY_NED = [3.299, 8.510, -8.459]      # the paper's pulley position, in the prepared files' z-down world
ATTACH_M = [-0.189, -0.096, -0.027]      # check_tether_gain.py, from the tethered (training) runs
HOLD_N_PER_M = 100.0                     # how much the reel and rig give: picked on ten runs, checked on the eleventh


def main(argv=None) -> int:
    src, out = (argv or sys.argv[1:])[:2]
    files = sorted(glob.glob(os.path.join(src, "*.csv")))
    teth = [f for f in files if "_limited_" in f]
    rand = [f for f in files if "_unlimited_random" in f]
    other = [f for f in files if "_unlimited_" in f and f not in rand]
    base = yaml.safe_load(open(os.path.join(HERE, "ingest_dfki_tether.yaml"), encoding="utf-8"))
    where = {"position": {"x": "pos_n", "y": "pos_e", "z": "pos_d"}, "anchor_m": PULLEY_NED, "attach_m": ATTACH_M,
             "files": "_limited_"}
    fits = {
        "ignored": (teth, {}),
        "tension": (teth, {"tether": {**where, "tension_column": "cable_tension_n"}}),
        "markers": (teth, {"tether": {"pull": {"x": "teth_Fx", "y": "teth_Fy", "z": "teth_Fz", "frame": "body"},
                                      "attach_m": ATTACH_M, "files": "_limited_"}}),
        "cable": (teth, {"tether": {**where, "cable": {"length_m": "from_positions", "water_density": 1025,
                                                       "anchor_stiffness_n_per_m": HOLD_N_PER_M}}}),
        "dropped": (teth + other, {"exclude_samples": [{"column": "tether_tension_peak_n", "above": 5}],
                                   "min_segment_s": 10}),
        "free": (other, {}),
    }
    for name, (train, extra) in fits.items():
        d = os.path.join(out, f"data_{name}")
        os.makedirs(d, exist_ok=True)
        for f in train + rand:
            # circle and serpentine go in the training session, so only the random runs are held out
            b = os.path.basename(f).replace("2025-01-02", "2025-01-01") if f in other else os.path.basename(f)
            pd.read_csv(f).to_csv(os.path.join(d, b), index=False)
        s = {**base, "vehicle": f"dfki_{name}", "source": {"files": f"data_{name}/*.csv"}, **extra}
        yaml.safe_dump(s, open(os.path.join(out, f"ingest_{name}.yaml"), "w"), sort_keys=False)
        print(f"{name}: {len(train)} training recordings, {len(rand)} held out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
