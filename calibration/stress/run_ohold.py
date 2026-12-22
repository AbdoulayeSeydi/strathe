"""OOI's REMUS rows with each attitude hold, on today's code (triage, 3 Dec: LIMITS "Real REMUS 600s ... not better than
holding course", and whether `attitude_hold: linear` should be the fins' default). Bars committed before either fit ran.

Why: at OOI's 1 Hz a fit holds each logged roll and pitch for a whole second, and the training objective at the O rows' fit
moves 13% between the two holds (~/strathe_triage/NOTES.md, ZOH on real data); #97's O rows all ran with today's hold.
On known truths `linear` fixed #97's recovery rows (PR 97); OOI's logs are the real-vehicle check.

Rows: #97's shared O fit (fin_rows_97._shared_fit: CP05MOAS-A6264_R00008's 4 most-turning recordings, seed 7, #97's flags,
the description fin_rows_97.remus600_spec writes) made twice on today's code, once per hold, each validated on every fly
row's held-out mission as fin_rows_97.run_real_row does, and scored where it turned as run_turning_row does:
  OH-<hold>-turns-{same-vehicle, other-vehicle, years-later, fresh-deployment, unseen}
  OH-<hold>-turning-{same-vehicle, other-vehicle, years-later, fresh-deployment, unseen}
The OOI logs are a local copy of ~/strathe_fin_data/ooi_prepared (byte-identical; the drive drops out).
Pre-registered bars: #97's own, unchanged: fly rows within fin_rows_97.REAL_FLY and heading no worse than holding course;
turning rows at least TURNING_MIN_WINDOWS windows, heading within REAL_FLY's and no worse than holding course. Reading,
fixed now: linear should become the fins' default if its rows pass at least as many bars as sample's and its median 30 s
heading is lower on at least 4 of the 5 held-out missions.
Run from calibration/: python3 stress/run_ohold.py"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import PY, record  # noqa: E402

F = "ohold"
CAL = os.path.dirname(HERE)
WORK = os.path.expanduser("~/strathe_triage/r_ohold")
LOCAL = os.path.join(WORK, "ooi_prepared")
HOLDS = ("sample", "linear")


def _bars() -> dict:
    import fin_rows_97 as FR
    return {"real_fly": FR.REAL_FLY, "turning_min_windows": FR.TURNING_MIN_WINDOWS, "holds": HOLDS,
            "reading": "linear default if >= sample's passes and lower heading on >= 4 of 5 missions"}


def bars_hash() -> str:
    return hashlib.sha256(json.dumps(_bars(), sort_keys=True).encode()).hexdigest()[:12]


def main() -> int:
    import fin_rows_97 as FR
    import run_97 as R
    if not os.path.isdir(LOCAL):
        shutil.copytree(FR.PREPARED, LOCAL)
    FR.PREPARED = LOCAL
    spec_of = FR.remus600_spec
    fly = [r for r, (t, _h, b, _w) in FR.REAL.items() if b == "fly" and t == FR.REAL["O-turns-same-vehicle"][0]]
    for hold in HOLDS:
        R.WORK = os.path.join(WORK, hold)

        def spec_with_hold(path, hold=hold):
            p = spec_of(path)
            raw = yaml.safe_load(open(p, encoding="utf-8"))
            raw["attitude_hold"] = hold
            open(p, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False))
            return p
        FR.remus600_spec = spec_with_hold
        t0 = time.time()
        shared, rc = FR._shared_fit(fly)
        for row in fly:
            (train, nt), (held, nh), _bar, what = FR.REAL[row]
            d = os.path.join(R.WORK, row)
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d + "/data")
            for f in FR._longest(train, nt) + FR._longest(held, nh):
                shutil.copy(f, d + "/data")
            dates = {re.search(r"(\d\d-\d\d-\d{4})", f).group(1) for f in FR._longest(held, nh)}
            spec = spec_with_hold(d + "/spec.yaml")
            if os.path.isdir(shared + "/fit"):
                shutil.copytree(shared + "/fit", d + "/fit", ignore=shutil.ignore_patterns("validation"))
                mp = d + "/fit/metrics.json"
                m = json.load(open(mp))
                m["dataset"]["heldout_dates"] = sorted(dates)
                json.dump(m, open(mp, "w"), indent=2)
                with open(d + "/fit.log", "w") as fh:
                    rc = rc or subprocess.run([PY, "validation.py", "--result", d + "/fit", "--data-dir", d + "/data", "--spec", spec,
                                               "--no-plots"], cwd=CAL, stdout=fh, stderr=subprocess.STDOUT).returncode
            name = row[len("O-turns-"):]
            vj = d + "/fit/validation/validation.json"
            if not os.path.exists(vj):
                record(F, f"OH-{hold}-turns-{name}", "real", hold, what, held, {"exit": rc, "bars": bars_hash()},
                       "a calibration and its validation", False, time.time() - t0)
                continue
            fr = json.load(open(vj))["fin_free_run"]
            c, h = fr["calibrated"], fr["straight_on"]
            n = {k: c[k]["median"] for k in FR.REAL_FLY}
            n.update({f"{k}_hold": h[k]["median"] for k in FR.REAL_FLY}, windows=fr["windows"],
                     diverged=fr["diverged"]["calibrated"], exit=rc, bars=bars_hash(), hold=hold)
            ok = all(n[k] is not None and n[k] <= FR.REAL_FLY[k] for k in FR.REAL_FLY) and not n["diverged"]
            ok = ok and n["heading_deg"] <= n["heading_deg_hold"]
            record(F, f"OH-{hold}-turns-{name}", "real", hold, f"{what} (attitude_hold {hold})", held, n,
                   f"30 s median within {FR.REAL_FLY}, and heading better than holding course", ok, time.time() - t0)
            t = fr.get("turning") or {}
            tc, th = t.get("calibrated") or {}, t.get("straight_on") or {}
            nt_ = {"windows": t.get("windows", 0), "turned_deg": t.get("turned_deg"), "heading_deg": tc.get("median"),
                   "heading_deg_p90": tc.get("p90"), "heading_deg_hold": th.get("median"), "bars": bars_hash(), "hold": hold}
            okt = (nt_["windows"] >= FR.TURNING_MIN_WINDOWS and nt_["heading_deg"] is not None
                   and nt_["heading_deg"] <= FR.REAL_FLY["heading_deg"] and nt_["heading_deg"] <= nt_["heading_deg_hold"])
            record(F, f"OH-{hold}-turning-{name}", "real", hold, f"{what}: where it turned (attitude_hold {hold})", "turning",
                   nt_, f"on at least {FR.TURNING_MIN_WINDOWS} turning windows: heading <= {FR.REAL_FLY['heading_deg']} and no "
                   "worse than holding course", okt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
