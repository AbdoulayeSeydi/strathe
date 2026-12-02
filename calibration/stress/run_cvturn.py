"""A Stonefish fin vehicle converted to MuJoCo turns as Stonefish does, now that MuJoCo's replay holds each fin's hinge
through the step (triage, 1 Dec; #97's CV-mujoco and CV-mujoco-first-turn). Bars committed before any of these ran.

Why: #97's CV-mujoco only asked for the turn's sign (0.006 against Stonefish's 0.109 rad/s passed it), and
CV-mujoco-first-turn failed (the first 0.1 s the wrong way). The cause was the replay's hinge, free during each step.

Disclosure: the first row is #97's own configuration, whose converted model the triage already flew on the fixed
replay (0.0986 against 0.1085 rad/s), so it isn't blind. The other three weren't flown in either engine before these
bars: another rudder angle, the x layout, less thrust.

Rows (#97's cross-engine vehicle: fin_more_97._layout_raw, Stonefish lift 4.0, converted by simfit.convert; 30 s on a
held rudder from 1.5 m/s; the steady turn is the mean yaw rate over the last 20 s, the first turn the peak in 5 s):
  CVT-cross-0.2-40N   (seen)   CVT-cross-0.1-40N   CVT-x-0.15-40N   CVT-cross-0.2-25N
Pre-registered bars, each row: MuJoCo's steady yaw rate within 20% of Stonefish's (MuJoCo's fluid model isn't a foil:
FINS.md), and its first turn the same sign as Stonefish's. Docker (Colima) for Stonefish.
Run from calibration/: python3 stress/run_cvturn.py [ROW ...]"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time

import numpy as np
import pandas as pd
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import PY, record  # noqa: E402

F = "cvturn"
CAL = os.path.dirname(HERE)
WORK = os.path.expanduser("~/strathe_triage/r_cvturn")
ROWS = {"CVT-cross-0.2-40N": ("cross", 0.2, 40.0), "CVT-cross-0.1-40N": ("cross", 0.1, 40.0),
        "CVT-x-0.15-40N": ("x", 0.15, 40.0), "CVT-cross-0.2-25N": ("cross", 0.2, 25.0)}
BARS = {"steady_rel": 0.20, "first_turn": "same sign", "n": 300, "steady_from": 100, "first_within": 50,
        "rows": ROWS}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]


def run(row: str) -> bool:
    import steering
    import fin_more_97 as FM
    import fin_rows_97 as A
    from simfit.adapters.mujoco import MujocoAdapter
    from simfit.core import FinRows
    t0 = time.time()
    layout, angle, thrust = ROWS[row]
    d = os.path.join(WORK, row)
    os.makedirs(d, exist_ok=True)
    raw = FM._layout_raw(layout)
    spec = d + "/spec.yaml"
    open(spec, "w").write(yaml.safe_dump(raw, sort_keys=False))
    act = steering.actuators_from(raw)
    sf = FM.ENGINES["stonefish"]
    open(d + "/auv.scn", "w").write(FM._model("stonefish", act, 4.0))
    r = subprocess.run([PY, "-m", "simfit.convert", "--to", "mujoco", "--scenario", d + "/auv.scn", "--robot", "auv",
                        "--reference-point", "0", "0", "0", "--stonefish-data", "/src/Tests/Data", "--replay-tool", sf[2],
                        "--out", d + "/out", "--spec", spec], cwd=CAL, capture_output=True, text=True)
    open(d + "/convert.log", "w").write(r.stdout + r.stderr)
    if r.returncode:
        return record(F, row, "cross engine", "mujoco", "convert with fins", "-",
                      {"exit": r.returncode, "said": (r.stdout + r.stderr)[-220:], "bars": BARS_HASH}, "converted", False,
                      time.time() - t0)
    n = BARS["n"]
    cols = {"cross": ("fin_rudder", "fin_elevator"), "x": ("fin_rudder", "fin_elevator")}[layout]
    df = pd.DataFrame({cols[0]: np.full(n, angle), cols[1]: np.zeros(n)})
    ctl, _ = steering.controls_from_frame(df, act)
    rows = FinRows([np.c_[np.tile([1.5, 0, 0, 0, 0, 0, 0, 0, 0, 1.0], (n, 1)), np.tile([thrust, 0, 0, 0, 0, 0], (n, 1)),
                          ctl[:, :len(act.fins)]]])
    rows.fins = tuple(f"fin_{f.name}" for f in act.fins)
    rows.actuators = act
    try:
        (V0, _), = A._fly_engine("stonefish", d + "/auv.scn", sf[2], d + "/w0", (0, rows.fins, rows), None)
        model = next(os.path.join(d, "out", x) for x in os.listdir(d + "/out") if x.endswith(".xml"))
        ad = MujocoAdapter(model, None)
        ad.dt = .1
        (V1, _), = ad.replay(ad.write_runnable(None, d + "/w1"), rows, d + "/w1")
    except Exception as e:
        return record(F, row, "cross engine", "mujoco", "fly in both", "-",
                      {"error": f"{type(e).__name__}: {e}"[:240], "bars": BARS_HASH}, "flown", False, time.time() - t0)
    k, w = BARS["steady_from"], BARS["first_within"]
    s0, s1 = float(np.nanmean(V0[k:, 5])), float(np.nanmean(V1[k:, 5]))
    peak = lambda V: float(V[:w, 5][np.nanargmax(np.abs(V[:w, 5]))])  # noqa: E731
    p0, p1 = peak(V0), peak(V1)
    rel = abs(s1 / s0 - 1) if abs(s0) > 1e-6 else float("inf")
    ok = rel <= BARS["steady_rel"] and s0 * s1 > 0 and p0 * p1 > 0
    return record(F, row, "cross engine", "mujoco", f"{layout}, rudder {angle} rad, {thrust:g} N: the converted vehicle "
                  "turns as Stonefish does", "-",
                  {"stonefish_steady": s0, "mujoco_steady": s1, "relative": round(rel, 4), "stonefish_first": p0,
                   "mujoco_first": p1, "stonefish_u": float(np.nanmean(V0[k:, 0])), "mujoco_u": float(np.nanmean(V1[k:, 0])),
                   "bars": BARS_HASH},
                  f"steady yaw rate within {BARS['steady_rel']:.0%} of Stonefish's; first turn the same sign", ok,
                  time.time() - t0)


if __name__ == "__main__":
    want = sys.argv[1:] or list(ROWS)
    sys.exit(0 if all([run(r) for r in want]) else 1)
