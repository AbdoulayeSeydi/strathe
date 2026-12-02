"""A late position sensor's delay, found and taken off, judged against a "before" fitted in the same run (triage, 1 Dec:
#96's B-applied-1, B-applied-fresh-1 and B-given-0). Bars committed before any of these fits ran.

Why: #96's applied rows took their "before" from the same recordings' earlier row (run_96.SAME_DATA, _reference). Those
rows (B-latency-1, B-latency-fresh-1) were rerun after calibrate began taking a clear delay off by default, so their
latest numbers are already corrected: B-latency-1 and B-applied-1 have the same skill to four places (0.9816). Against
that, a correction can't win back half of a gap that is already closed, and B-given-0 (nothing taken off, 0.876) can't
be within 0.005 of it. The product wasn't at fault; the bars' baseline was.

Rows (#96's BlueROV2 truth and sensor set, run_96.NOMINAL, with the fixes 1 s late; NEW recordings, training runs 5-6
of 12-01-2024 where #96 used 1-2 and 3-4, noise seed 962 where #96 used 96 and 961; #96's calibrate flags; three fits
in one run):
  before   the fixes 1 s late, delay_s: 0 in the description: nothing taken off
  applied  the same recordings, nothing said: the delay found in the fixes and taken off
  on time  the same recordings with the fixes on time, nothing said
Pre-registered bars (#96's own, run_96._judge_applied, unchanged in value):
  DB-applied-1  applied: found in the fixes, 0.5-2.0 s taken off, mean held-out truth skill at least half way from
                before's to on time's (APPLIED_OF_GAP 0.5)
  DB-given-0    before: 0 s taken off, from the description, and the fixes still found clearly late (>= 0.5 s), so the
                report says to check the value
  DB-on-time-0  on time: nothing taken off
Run from calibration/: python3 stress/run_delaybase.py"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import record  # noqa: E402

F = "delaybase"
WORK = os.path.expanduser("~/strathe_triage/r_delaybase")
SEED = 962
LATE = 1.0
BARS = {"applied_of_gap": 0.5, "found_s": [0.5, 2.0], "given_late_s": 0.5, "seed": SEED, "late_s": LATE,
        "train": "12-01-2024 runs 5-6"}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]


def _data(late: float) -> str:
    import run_96 as R
    S = R.S
    root = os.path.join(WORK, "synthetic", f"late-{late:g}")
    if not os.path.exists(os.path.join(root, "data", R.HELD_FILE)):
        src = S.reference_sources(R.TRAIN)[4:6] + S.reference_sources(R.HELD, 1)
        S.truth_dataset(root, src, sensors=R._with(position={"delay_s": late}), seed=SEED)
    return root


def _spec(delay_given) -> str:
    import run_96 as R
    if delay_given is None:
        return R.S.SPEC_BLUEROV2
    raw = yaml.safe_load(open(R.S.SPEC_BLUEROV2, encoding="utf-8"))
    raw["sensors"] = {"usbl": {"delay_s": delay_given}}
    p = os.path.join(WORK, "specs", "given-0.yaml")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(yaml.safe_dump(raw, sort_keys=False))
    return p


def _fit(name: str, late: float, delay_given) -> dict:
    import run_96 as R
    root = _data(late)
    out = os.path.join(WORK, "fits", name)
    if not os.path.exists(os.path.join(out, "metrics.json")):
        R._calibrate(os.path.join(root, "data"), out, [], spec=_spec(delay_given))
    sc = R._score(out, root)
    d = (sc.get("fix_delays") or {}).get("usbl") or {}
    return {"mean_skill": sc["mean_skill"], "skill": sc["skill"], "took": d.get("applied_s"),
            "from": d.get("applied_from"), "late": d.get("late"), "delay_s": d.get("delay_s")}


def main() -> int:
    import run_96 as R
    R.WORK = WORK   # run_96's own folder is read-only here: its datasets and fits go to this one
    before, applied, on_time = _fit("before", LATE, 0.0), _fit("applied", LATE, None), _fit("on-time", 0.0, None)
    nums = {"before": before, "applied": applied, "on_time": on_time, "bars": BARS_HASH}
    data = "synthetic BlueROV2 (new recordings, seed 962)"
    bar = before["mean_skill"] + BARS["applied_of_gap"] * (on_time["mean_skill"] - before["mean_skill"])
    lo, hi = BARS["found_s"]
    ok1 = (applied["from"] == "found in the fixes" and applied["took"] is not None and lo <= applied["took"] <= hi
           and applied["mean_skill"] >= bar)
    ok2 = (before["took"] == 0.0 and "description" in str(before["from"]) and bool(before["late"])
           and (before["delay_s"] or 0) >= BARS["given_late_s"])
    ok3 = on_time["took"] == 0.0
    r = [record(F, "DB-applied-1", "position latency", "1 s late, found and taken off",
                "a late USBL's delay found and taken off, against the same recordings with nothing taken off", data, nums,
                f"found in the fixes, {lo}-{hi} s taken off; mean skill >= {bar:.4f} (half way from before's "
                f"{before['mean_skill']} to on time's {on_time['mean_skill']})", ok1),
         record(F, "DB-given-0", "position latency", "1 s late, delay_s: 0 given",
                "the description's 0 s taken as said, and the fixes still found late", data, nums,
                f"0 s taken off, from the description; the fixes found >= {BARS['given_late_s']} s late", ok2),
         record(F, "DB-on-time-0", "position latency", "on time", "nothing taken off when the fixes are on time", data,
                nums, "0 s taken off", ok3)]
    return 0 if all(r) else 1


if __name__ == "__main__":
    sys.exit(main())
