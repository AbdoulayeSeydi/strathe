#!/usr/bin/env python3
"""
score_tether_study.py -- the table of prepare_tether_study.py's fits: skill on the 4 free recordings no fit trained on (the number
#63 quotes: 1 - error / error of assuming no motion, full replay), and the surge drag each fit found.

    python score_tether_study.py <study folder>
"""
import json
import os
import sys

import yaml

FITS = ("ignored", "tension", "markers", "cable", "dropped", "free")
AXES = (("surge", 0), ("sway", 1), ("heave", 2), ("roll", 3), ("pitch", 4), ("yaw", 5))


def main(folder: str) -> int:
    print("| The tether | seed | " + " | ".join(a for a, _ in AXES) + " | surge drag at 0.5 m/s, N | training cost | converged |")
    print("|---|---|" + "---|" * (len(AXES) + 3))
    for f in FITS:
        for seed in (63, 64):
            d = os.path.join(folder, f"fit_{f}_s{seed}")
            if not os.path.exists(os.path.join(d, "metrics.json")):
                print(f"| {f} | {seed} | not finished |")
                continue
            m = json.load(open(os.path.join(d, "metrics.json"), encoding="utf-8"))
            p = yaml.safe_load(open(os.path.join(d, "calibrated_parameters.yaml"), encoding="utf-8"))["parameters"]
            sk = m["skill_vs_zero"]["calibrated_heldout_full_replay"]
            print(f"| {f} | {seed} | " + " | ".join(f"{sk[i]:+.2f}" for _, i in AXES)
                  + f" | {-(p['Xu'] + 0.5 * p['Xuu']) * 0.5:.1f} | {m['optimizer']['cost']:.1f} | {m['optimizer']['converged']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
