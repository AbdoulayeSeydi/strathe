"""Is describe-stonefish's failed bay-day row (#95 E-alpha-describe-stonefish-bayout, -0.060 against the hand-written
description) its evaluation budget, or the description? (triage 1 Dec, ~/strathe_triage/TRIAGE.md E5.) Bars committed
before either fit ran.

Why: the #95 row ran with run_95's flags and the default --max-nfev 100. Both of its fits stopped on that budget
without converging: the hand-written description's at cost 2.042, describe-stonefish's at 2.180, whose round before the
water current's last re-estimate had converged at 2.206. The row failed on two counts: mean held-out skill 0.123
against 0.183 (the bar allows 0.05), and the hand fit's Mqq outside describe-stonefish's limits for it. Budget can only
explain the first.

Rows (URI's ALPHA RISE logs as #95 ran them, runs/ingest_I0; both descriptions byte-identical copies of #95's inputs
in ~/strathe_triage/local/e5, since the drive holding them keeps dropping out; seed 95; #95's flags with three times
the budget):
  E5-hand-bayout-300        the hand-written description (URI's alpha_rise_spec.yaml), sha256 0b8b22013592...
  E5-stonefish-bayout-300   describe-stonefish's description (#95's alpha-describe-stonefish.yaml), 7420f54188f5...
Pre-registered bar: #95's own (run_95.compare), unchanged: describe-stonefish's mean held-out skill within 0.05 of the
hand-written one's or better; every value the hand fit found inside describe-stonefish's limits (one pinned at a hand
limit: pinned at the same end in both); no more values pinned. Reading, fixed now: if it passes, the #95 failure was
budget; if it fails with Mqq cut off again, the limits describe-stonefish writes for Mqq are too narrow for this
vehicle; if it fails on skill with both fits converged, the description is worse at this budget, not the optimizer.
The old row is not re-scored.
Run from calibration/: python3 stress/run_e5budget.py [fits|score]"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys

import numpy as np
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import record, strathe  # noqa: E402

F = "e5budget"
LOCAL = os.path.expanduser("~/strathe_triage/local/e5")
WORK = os.path.expanduser("~/strathe_triage/r_e5")
LOGS = os.path.join(LOCAL, "ingest_I0")
SPECS = {"hand": os.path.join(LOCAL, "alpha_rise_hand.yaml"),
         "stonefish": os.path.join(LOCAL, "alpha-describe-stonefish.yaml")}
SHA = {"hand": "0b8b22013592", "stonefish": "7420f54188f5"}
BARS = {"skill_margin": 0.05, "cut_off": "none", "pinned": "no more than the hand fit", "seed": 95,
        "flags": "--heldout-dates 05-12-2025 --estimate-current --workers 2 --skip-identifiability --max-nfev 300"}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]


def _out(which: str) -> str:
    return os.path.join(WORK, f"E5-{which}-bayout-300")


def fits() -> None:
    for which, spec in SPECS.items():
        got = hashlib.sha256(open(spec, "rb").read()).hexdigest()[:12]
        if got != SHA[which]:
            raise SystemExit(f"{spec} changed: {got}, not {SHA[which]}")
    for which in ("stonefish", "hand"):
        out = _out(which)
        if os.path.exists(os.path.join(out, "metrics.json")):
            continue
        shutil.rmtree(out, ignore_errors=True)
        strathe(["calibrate", "--data", LOGS, "--spec", SPECS[which], "--name", os.path.basename(out), "--out", out,
                 "--seed", str(BARS["seed"]), *BARS["flags"].split()], out + ".log")


def _result(which: str) -> dict:
    from calibration_report import pinned_parameters
    from dynamics_model import CalibrationParameters
    from optimizer import load_vehicle_spec
    out = _out(which)
    m = json.load(open(os.path.join(out, "metrics.json")))
    params = CalibrationParameters(**yaml.safe_load(open(os.path.join(out, "calibrated_parameters.yaml")))["parameters"])
    skill = m["skill_vs_zero"]["calibrated_heldout_full_replay"]
    pinned = pinned_parameters(params, load_vehicle_spec(SPECS[which]))
    opt = m.get("optimizer") or m.get("optimizer_summary") or {}
    return {"out": out, "mean_skill": round(float(np.mean(skill)), 4), "skill": [round(x, 3) for x in skill],
            "pinned": [p["name"] for p in pinned], "pinned_at": {p["name"]: p["bound"] for p in pinned},
            "params": dict(zip(params.param_names, (float(x) for x in params.to_vector()))),
            "converged": opt.get("converged"), "cost": opt.get("cost"), "nfev": opt.get("nfev")}


def score() -> int:
    import run_95
    hand, gen = _result("hand"), _result("stonefish")
    run_95.F = F
    before = len(open(os.path.join(HERE, f"results_{F}.csv")).read().splitlines()) if os.path.exists(
        os.path.join(HERE, f"results_{F}.csv")) else 0
    run_95.compare("E5-stonefish-bayout-300", hand, gen, SPECS["stonefish"],
                   "ALPHA RISE: describe-stonefish's spec, three times #95's budget", "ALPHA RISE (05-12-2025 held out)")
    record(F, "E5-fits", "convergence", f"hand {hand['converged']}, stonefish {gen['converged']}",
           "both fits at --max-nfev 300: converged, training cost, calls (information, not a bar)",
           "ALPHA RISE (05-12-2025 held out)",
           {"bars": BARS_HASH, "hand": {k: hand[k] for k in ("converged", "cost", "nfev")},
            "stonefish": {k: gen[k] for k in ("converged", "cost", "nfev")}}, "recorded", True)
    rows = open(os.path.join(HERE, f"results_{F}.csv")).read().splitlines()[max(before, 1):]
    return 0 if all(",pass," in r for r in rows) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["score"]:
        sys.exit(score())
    fits()
