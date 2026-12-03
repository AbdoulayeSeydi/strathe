"""Was #97's T-prestero-slow the attitude hold? (triage, 1 Dec; ~/strathe_triage/TRIAGE.md.) Bars committed before
either fit ran.

Why: T-prestero-slow (Prestero's REMUS at 1000 rpm, 0.26 m/s) missed 30 s heading by 10.4 deg (bar 5). It isn't the
data: Prestero's own equations fly its held-out flights to 0.08 and 0.02 deg. The fits held each logged roll and pitch
for the whole 0.1 s step (sample), the flaw `attitude_hold: linear` fixed for #97's recovery rows (stress/run_hold.py);
the T rows were never rerun with it.

Rows (#97's T-prestero-slow recipe, run_97.run_truth: Prestero's REMUS, rich manoeuvres, 1000 rpm, 900 s training,
600 s held out, 10 Hz; on NEW recordings, data seed 12 where #97 used 11; fit seed 7, #97's flags):
  TS-slow-sample   today's hold (the control)
  TS-slow-linear   attitude_hold: linear
Pre-registered bars: #97's own flight bars (run_97.FLY and TURN_OF_HOLD), unchanged, on each row. Reading, fixed now:
linear passes and sample fails -> T-prestero-slow was the hold; both fail -> not the hold (model form or the fit);
both pass -> the old failure was those recordings.
Run from calibration/: python3 stress/run_tslow.py [ROW ...]"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import record  # noqa: E402

F = "tslow"
WORK = os.path.expanduser("~/strathe_triage/r_tslow")
ROWS = {"TS-slow-sample": "sample", "TS-slow-linear": "linear"}
DATA_SEED = 12


def _bars() -> dict:
    import run_97 as R
    return {"fly": R.FLY, "turn_of_hold": R.TURN_OF_HOLD, "nfev": R.NFEV, "data_seed": DATA_SEED, "rpm": 1000.0,
            "rows": ROWS}


def bars_hash() -> str:
    return hashlib.sha256(json.dumps(_bars(), sort_keys=True).encode()).hexdigest()[:12]


def run(rid: str) -> bool:
    import fin_truth as T
    import run_97 as R
    t0 = time.time()
    d = os.path.join(WORK, rid)
    data, out = d + "/data", d + "/fit"
    os.makedirs(d, exist_ok=True)
    if not os.path.isdir(data):
        T.write_set("prestero", data, "rich", train_s=900.0, rate=10.0, seed=DATA_SEED, rpm=1000.0)
    spec = T.vehicle_spec("prestero", d + "/spec.yaml")
    raw = yaml.safe_load(open(spec, encoding="utf-8"))
    raw["attitude_hold"] = ROWS[rid]
    open(spec, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False))
    rc = R._calibrate(data, spec, out, 10.0, ["--sensors", "velocity"])
    secs = time.time() - t0
    vj = os.path.join(out, "validation", "validation.json")
    if not os.path.exists(vj):
        return record(F, rid, "truth", "prestero", f"a slow vehicle, attitude_hold {ROWS[rid]}", "rich",
                      {"exit": rc, "bars": bars_hash()}, "a calibration and its validation", False, secs)
    ok, n = R.judge_flight(json.load(open(vj)))
    said = open(os.path.join(out, "metrics.json"), encoding="utf-8").read()   # written only when not sample
    n.update(exit=rc, bars=bars_hash(), hold="linear" if '"vehicle_attitude_hold": "linear"' in said else "sample")
    exp = (f"30 s median heading <= {R.FLY['heading_deg']}, pitch <= {R.FLY['pitch_deg']}, depth <= {R.FLY['depth_m']}; "
           f"turn rate <= {R.TURN_OF_HOLD} of holding")
    return record(F, rid, "truth", "prestero", f"a slow vehicle, attitude_hold {ROWS[rid]}", "rich", n, exp, ok, secs)


if __name__ == "__main__":
    want = sys.argv[1:] or list(ROWS)
    sys.exit(0 if all([run(r) for r in want]) else 1)
