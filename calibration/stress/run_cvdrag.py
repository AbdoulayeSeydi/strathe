"""A Stonefish vehicle converted to MuJoCo goes as fast as in Stonefish and turns as it does, now that the converter
matches the source's hull drag at cruise and writes each fin as Stonefish's rudder is (its lift, no drag) (triage, 2 Dec:
run_cvturn.py's rows passed their turn bar but ran 13-17% fast). Bars committed before any of these ran.

Why: the converter wrote MuJoCo's hull drag as a fixed 0.5, keeping Stonefish's quadratic drag and dropping its viscous
one, and gave the fins drag Stonefish's rudders don't have and a fixed lift. Disclosure: the new converter was built
while flying run_cvturn.py's four configurations against their recorded Stonefish flights (2-3% on the turn, 0-3% on
speed); none of the rows below was flown in either engine before these bars, and two are a torpedo, a hull shape the
CVT rows didn't have.

Rows (#97's cross-engine fins: fin_more_97._layout_raw, Stonefish lift 4.0; "sphere" is #97's hull, "torpedo" a 0.955 m
x 0.2 m cylinder of the same 30 kg, neutral; converted by simfit.convert; 30 s from 1.5 m/s; steady = the mean over the
last 20 s, the first turn the peak yaw rate in 5 s):
  CVD-sphere-cross-0.15-60N   CVD-sphere-x-0.1-30N   CVD-torpedo-cross-0.15-40N   CVD-torpedo-straight-40N
Pre-registered bars, each row: MuJoCo's steady forward speed within 5% of Stonefish's; with a rudder, its steady yaw
rate within 10% of Stonefish's and its first turn the same sign. Docker (Colima) for Stonefish.
Run from calibration/: python3 stress/run_cvdrag.py [ROW ...]"""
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

F = "cvdrag"
CAL = os.path.dirname(HERE)
WORK = os.path.expanduser("~/strathe_triage/r_cvdrag")
ROWS = {"CVD-sphere-cross-0.15-60N": ("sphere", "cross", 0.15, 60.0), "CVD-sphere-x-0.1-30N": ("sphere", "x", 0.1, 30.0),
        "CVD-torpedo-cross-0.15-40N": ("torpedo", "cross", 0.15, 40.0), "CVD-torpedo-straight-40N": ("torpedo", "cross", 0.0, 40.0)}
TORPEDO = ('<external_part name="Hull" type="cylinder" physics="submerged" buoyant="true"><dimensions radius="0.1" height="0.955"/>'
           '<origin rpy="0.0 1.5707963 0.0" xyz="0.0 0.0 0.0"/>')
BARS = {"speed_rel": 0.05, "steady_rel": 0.10, "first_turn": "same sign", "n": 300, "steady_from": 100, "first_within": 50,
        "rows": ROWS, "torpedo": TORPEDO}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]


def run(row: str) -> bool:
    import steering
    import fin_more_97 as FM
    import fin_rows_97 as A
    from simfit.adapters.mujoco import MujocoAdapter
    from simfit.core import FinRows
    t0 = time.time()
    hull, layout, angle, thrust = ROWS[row]
    d = os.path.join(WORK, row)
    os.makedirs(d, exist_ok=True)
    raw = FM._layout_raw(layout)
    spec = d + "/spec.yaml"
    open(spec, "w").write(yaml.safe_dump(raw, sort_keys=False))
    act = steering.actuators_from(raw)
    sf = FM.ENGINES["stonefish"]
    scn = FM._model("stonefish", act, 4.0)
    if hull == "torpedo":
        import re
        scn, k = re.subn(r'<external_part name="Hull" type="sphere"[^>]*><dimensions radius="[^"]+"/><origin [^>]*/>', TORPEDO, scn)
        if k != 1:
            raise RuntimeError("the torpedo hull didn't replace the sphere")
    open(d + "/auv.scn", "w").write(scn)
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
    u0, u1 = float(np.nanmean(V0[k:, 0])), float(np.nanmean(V1[k:, 0]))
    peak = lambda V: float(V[:w, 5][np.nanargmax(np.abs(V[:w, 5]))])  # noqa: E731
    p0, p1 = peak(V0), peak(V1)
    urel = abs(u1 / u0 - 1)
    ok = urel <= BARS["speed_rel"]
    rel = None
    if angle:
        rel = abs(s1 / s0 - 1) if abs(s0) > 1e-6 else float("inf")
        ok = ok and rel <= BARS["steady_rel"] and s0 * s1 > 0 and p0 * p1 > 0
    exp = f"steady speed within {BARS['speed_rel']:.0%} of Stonefish's" + (
        f"; steady yaw rate within {BARS['steady_rel']:.0%}; first turn the same sign" if angle else "")
    return record(F, row, "cross engine", "mujoco", f"{hull} hull, {layout}, rudder {angle} rad, {thrust:g} N: the converted "
                  "vehicle goes and turns as in Stonefish", "-",
                  {"stonefish_u": u0, "mujoco_u": u1, "speed_relative": round(urel, 4), "stonefish_steady": s0,
                   "mujoco_steady": s1, "relative": None if rel is None else round(rel, 4), "stonefish_first": p0,
                   "mujoco_first": p1, "bars": BARS_HASH}, exp, ok, time.time() - t0)

if __name__ == "__main__":
    want = sys.argv[1:] or list(ROWS)
    sys.exit(0 if all([run(r) for r in want]) else 1)
