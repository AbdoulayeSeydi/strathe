"""
#100's regression rows: a calibration made with main's code against the same calibration made with this branch's.
Same data, spec, seed, budget and flags; only the code differs. Main's code is this branch's merge base with
origin/main, unpacked from git (`git archive`) into ~/strathe_sensor_data/main_base/<commit>, so it can't be a
working tree with edits in it. Each result records that commit.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

import numpy as np
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
PY = sys.executable
BASE_ROOT = os.path.expanduser("~/strathe_sensor_data/main_base")


def main_commit() -> str:
    return subprocess.run(["git", "merge-base", "HEAD", "origin/main"], cwd=CAL, capture_output=True, text=True,
                          check=True).stdout.strip()


def branch_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=CAL, capture_output=True, text=True,
                          check=True).stdout.strip()


def main_tree() -> tuple:
    """(main's calibration folder, its commit), unpacked once per commit."""
    sha = main_commit()
    root = os.path.join(BASE_ROOT, sha[:12])
    cal = os.path.join(root, "calibration")
    if not os.path.exists(os.path.join(root, "UNPACKED")):
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(root)
        archive = subprocess.run(["git", "archive", sha, "calibration"], cwd=os.path.dirname(CAL), capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", root], input=archive, check=True)
        open(os.path.join(root, "UNPACKED"), "w").write(sha + "\n")
    return cal, sha


def calibrate(cal: str, data: str, spec: str, out: str, held, nfev: int, flags=(), seed: int = 7) -> dict:
    """`strathe_cli.py calibrate` run from the calibration folder `cal` (main's or this branch's). One worker, so the
    two runs evaluate in the same order."""
    t0 = time.time()
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".log", "w", encoding="utf-8") as f:
        rc = subprocess.run([PY, "strathe_cli.py", "calibrate", "--data", data, "--spec", spec, "--out", out,
                             "--name", os.path.basename(out), "--max-nfev", str(nfev), "--seed", str(seed),
                             "--workers", "1", "--heldout-dates", *held, "--skip-identifiability", *flags],
                            cwd=cal, stdout=f, stderr=subprocess.STDOUT).returncode
    return {"exit": rc, "seconds": round(time.time() - t0, 1)}


def parameters(out: str) -> dict:
    path = os.path.join(out, "calibrated_parameters.yaml")
    return yaml.safe_load(open(path))["parameters"] if os.path.exists(path) else {}


def largest_difference(a: dict, b: dict) -> tuple:
    """(the largest relative difference between two fits' values, the names only one of them has)."""
    only = sorted(set(a) ^ set(b))
    worst = 0.0
    for k in set(a) & set(b):
        x, y = float(a[k]), float(b[k])
        worst = max(worst, abs(x - y) / max(abs(x), abs(y), 1e-12))
    return (float("inf") if not a or not b else worst), only


def pair(tag: str, work: str, data: str, spec: str, held, nfev: int, flags=()) -> dict:
    """The same calibration on main's code and on this branch's: both folders, exits and the comparison."""
    main_cal, sha = main_tree()
    out = {}
    for who, cal in (("main", main_cal), ("branch", CAL)):
        d = os.path.join(work, "regression", f"{tag}-{who}")
        out[who] = {"dir": d, **calibrate(cal, data, spec, d, held, nfev, flags)}
    diff, only = largest_difference(parameters(out["main"]["dir"]), parameters(out["branch"]["dir"]))
    return {"main_commit": sha, "branch_commit": branch_commit(), "main": out["main"], "branch": out["branch"],
            "largest_relative_difference": diff, "names_in_one_only": only}


def linked_data(dest: str, files: list) -> str:
    """A data folder of symlinks to the chosen recordings."""
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    for f in files:
        os.symlink(f, os.path.join(dest, os.path.basename(f)))
    return dest
