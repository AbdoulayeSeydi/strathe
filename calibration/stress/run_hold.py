"""Proof of the replay's linear attitude hold for fin vehicles (VehicleConstants.attitude_hold; triage 28 Nov,
~/strathe_triage/TRIAGE.md E1). Bars committed before any of these rows' fits ran.

Why: #97's recovery rows (Strathe's own fin model as the truth) missed fin lift by 2-13% on clean logs, read as "a short log
keeps the first stage". Scoring the fit's own first-stage objective found the truth isn't its minimum: the replay held each
sample's roll/pitch for 0.1 s, while the truth's attitude moves every sub-step. With the attitude interpolated the truth was
the minimum on every clean row (truth 1e-8 to 4e-6 against the fits' 1e-5 to 1e-4).

The rows: every #97 recovery row (P-*: 30, PW-*: 35, the same options and bars) on OTHER recordings (STREAM: their random
fins and noise come from another stream, so no number here was looked at before), twice:
  PH-<row>  attitude_hold: linear
  PS-<row>  attitude_hold: sample (today), the control on the same recordings
Pre-registered bars:
  each PH row: fin lift (or its one value) within RECOVER_CLEAN (2%) clean, RECOVER_NOISY (10%) with noise or fixes, as #97;
  nothing that works breaks: every PH row whose PS row passes passes too;
  the hold helps: PH passes at least as many rows as PS, and the clean PH rows' median error is under half the PS rows'.
A failure is recorded, not re-run, and the default stays "sample" unless all three hold.
Run from calibration/:  python3 stress/run_hold.py [ROW-PREFIX ...]"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

STREAM = 2811                       # the recordings' random stream offset (the #97 rows used 0)
WORK = os.path.expanduser("~/strathe_triage/r_hold")
BARS = {"recover_clean": 0.02, "recover_noisy": 0.10, "stream": STREAM, "control": "PS-<row> on the same recordings",
        "no_breaks": "every PH row whose PS row passes passes", "helps": "PH passes >= PS passes; clean PH median error < 0.5 x PS"}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
F = "hold"


def rows() -> dict:
    import fin_more_97 as M
    import fin_rows_97 as A
    base = {**A.RECOVER, **M.pair_options()}
    out = {}
    for r, o in base.items():
        if not (r.startswith("P-") or r.startswith("PW-")):
            continue
        for tag, hold in (("PH", "linear"), ("PS", "sample")):
            out[f"{tag}-{r}"] = {**o, "hold": hold, "stream": STREAM, "work": WORK, "feature": F, "bars_hash": BARS_HASH}
    return out


def run(prefixes) -> int:
    import fin_rows_97 as A
    todo = rows()
    for r, o in todo.items():
        if prefixes and not any(r[3:].startswith(p) or r.startswith(p) for p in prefixes):
            continue
        A.RECOVER[r] = o
        A.run_recover_row(r)
    return 0


def summary() -> dict:
    import numpy as np
    from common import results_path
    last = {}
    for r in csv.DictReader(open(results_path(F))):
        last[r["row"]] = r
    pairs = sorted({k[3:] for k in last})
    out = {"bars": BARS_HASH, "rows": {}}
    for p in pairs:
        h, s = last.get("PH-" + p), last.get("PS-" + p)
        err = lambda r: max(v for k, v in json.loads(r["numbers"]).items() if k in ("a", "b", "param")) if r else None  # noqa: E731
        out["rows"][p] = {"linear": (h and h["passed"], err(h)), "sample": (s and s["passed"], err(s))}
    ph = [v["linear"] for v in out["rows"].values() if v["linear"][0]]
    ps = [v["sample"] for v in out["rows"].values() if v["sample"][0]]
    breaks = [p for p, v in out["rows"].items() if v["sample"][0] == "pass" and v["linear"][0] != "pass"]
    clean = [p for p in out["rows"] if p.startswith("P-") and "fixes" not in p and "noise" not in p]
    med = lambda k: float(np.median([out["rows"][p][k][1] for p in clean if out["rows"][p][k][1] is not None]))  # noqa: E731
    out.update(ph_pass=sum(x[0] == "pass" for x in ph), ps_pass=sum(x[0] == "pass" for x in ps), breaks=breaks,
               clean_median_linear=med("linear"), clean_median_sample=med("sample"))
    out["all_bars_met"] = (not breaks and out["ph_pass"] >= out["ps_pass"]
                           and out["clean_median_linear"] < 0.5 * out["clean_median_sample"])
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["summary"]:
        print(json.dumps(summary(), indent=1))
    else:
        sys.exit(run(sys.argv[1:]))
