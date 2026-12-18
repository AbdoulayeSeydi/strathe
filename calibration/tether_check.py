"""Do the tethered recordings help? (strathe calibrate --check-tethered, TETHER.md)

A cable's pull is never known exactly, so tethered recordings can make a calibration worse even after the pull is taken out.
With free recordings to judge by, that can be measured. The free training recordings are cut into two halves; each half is
predicted by two fits that didn't see it: one on the other half, one on the other half and the tethered recordings. The
tethered ones are used only if they predicted better. The held-out sessions take no part."""
from __future__ import annotations

import os
import shutil

AXES = (0, 1, 2, 5)          # surge, sway, heave, yaw: what thrusters drive on these vehicles (roll and pitch: free-decay tests)
FOLDER, RECORD = "tether_check", "tether_check.json"
WAYS = ("free", "free_and_tethered")


def groups(report: dict, train_files: list) -> tuple:
    """(free, tethered) training recordings, as {source file: [CSV paths]}: pieces cut from one log stay together."""
    info = {f["output"]: f for f in report.get("files", []) if f.get("output")}
    free, tied = {}, {}
    for p in train_files:
        f = info.get(os.path.basename(p), {})
        (tied if "tether" in f else free).setdefault(f.get("file", p), []).append(p)
    return free, tied


def halves(free: dict, rows) -> list:
    """Two halves of the free recordings, as even in length as whole recordings allow."""
    size = {k: sum(rows(p) for p in v) for k, v in free.items()}
    out, total = ([], []), [0, 0]
    for k in sorted(free, key=lambda k: (-size[k], k)):
        i = int(total[1] < total[0])
        out[i].extend(free[k])
        total[i] += size[k]
    return [sorted(h) for h in out]


def stage(folder: str, files: list, data: str) -> None:
    """A data folder with just these recordings, and the conversion's own report (rate, torque convention) and currents."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    for p in files:
        shutil.copy2(p, folder)
    for n in ("ingest_report.json", "currents.csv"):
        if os.path.exists(os.path.join(data, n)):
            shutil.copy2(os.path.join(data, n), folder)


def score(metrics: dict) -> float:
    """Average skill over AXES on the half that fit didn't see; minus infinity if the simulation blew up on any of it."""
    sk = metrics["skill_vs_zero"]
    if ((sk.get("diverged_heldout") or {}).get("full_replay") or 0) > 0:
        return float("-inf")
    v = [float(sk["calibrated_heldout_full_replay"][i]) for i in AXES]
    return sum(v) / len(v) if all(x == x for x in v) else float("-inf")


def choose(scores: dict) -> str:
    """The tethered recordings have to earn their place: on a tie, the free ones alone."""
    mean = {w: sum(scores[w]) / len(scores[w]) for w in WAYS}
    return WAYS[1] if mean[WAYS[1]] > mean[WAYS[0]] else WAYS[0]


def sentence(record: dict) -> str:
    """For the report and the terminal."""
    s = record["scores"]
    line = "; ".join(f"{name} {sum(s[w]) / len(s[w]):.2f} ({', '.join(f'{x:.2f}' for x in s[w])})"
                     for w, name in zip(WAYS, ("free recordings alone", "with the tethered ones")))
    used = ("were used: they predicted free recordings better" if record["chosen"] == WAYS[1] else
            "were left out: they didn't predict free recordings better")
    return (f"**Tethered recordings {used}.** Each half of the free training recordings was predicted by fits that didn't see "
            f"it. Average skill over surge, sway, heave and yaw, with each half's in brackets: {line}. A small difference between "
            f"two halves is weak evidence either way.")
