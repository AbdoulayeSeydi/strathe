#!/usr/bin/env python3
"""
#100 Part 2's proof: hover vehicles fit on their own attitude (`strathe calibrate --attitude flights`,
run_calibration.attitude_flight_stage). Bars (BARS, hashed) are committed before any row runs; results carry the hash.

    python stress/run_100b.py list | known | real | regression | all
    python stress/run_100b.py fits known | real [rows]   # only the calibrations (no scores, no rows)

Every case is calibrated twice, the same data, seed and budget: `--attitude logged` (today's fit, the baseline) and
`--attitude flights`. Both are then scored the same way, flying their own attitude (fast_dynamics.simulate_own_attitude,
as a simulator would): 30 s flights from the real state every 10 s of the held-out recordings, scored at 3, 10 and 30 s
on the geodesic attitude error (validation.geodesic_deg), the velocity error and the position drift, and whether
the flight diverged.

Known truth: stress/synthetic_100.interior_truth(upright=True) flying its own attitude (synthetic_96 attitude: own),
DVL 0.02 m/s and gyro 0.003 rad/s noise, from the #100 final-evaluation recordings (stress/partitions_100.json) as in
#100a: small 4 recordings of 14 Feb, large 12 (14 and 19 Feb), 19-02-2024-run1 held out and scored. 10 small
seeds and 5 large ones (the plan's 10 x 16 cut to 5 x 12 for time). The flights' length and weight are the fin
stage's (fin_fit.FLIGHT_S 10 s), not tuned for hover vehicles.

Rows:
  K-small, K-large             known truth: attitude at 10 s at least 25% better, velocity skill not worse, no more
                               flights diverging
  R-tank, R-dfki, R-kth, R-uri real vehicles, held out on their #100 final-evaluation date: velocity skill and drift
                               not worse, no more flights diverging; the attitude change reported, not required
  R-remus-regression           a fin vehicle's fit is unchanged: OOI's REMUS 600 (#97's real logs, 3 recordings of the
                               turning mission, 1 of another held out, 1 Hz, 20 evaluations) calibrated with main's code
                               and with this branch's (stress/main_baseline_100.py); every value and the fin
                               validation's 30 s heading, pitch and depth errors the same. Added 21 Nov, after the four
                               real rows were scored; its bars (REGRESSION_BARS, own hash) committed before it ran
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path[:0] = [HERE, CAL]
os.chdir(CAL)

import run_96 as R          # noqa: E402
import synthetic_96 as S    # noqa: E402
import synthetic_100 as T    # noqa: E402
from common import record   # noqa: E402

F = "100b"
WORK = os.path.expanduser("~/strathe_sensor_data/r100b")
NOISE = {"dvl": {"noise": 0.02}, "gyro": {"noise": 0.003}}
HELD = ("19-02-2024",)
MODES = ("logged", "flights")

BARS = {
    "known_geodesic_ratio_max": 0.75,          # median 10 s geodesic error over every held-out flight of every seed,
                                               # flights / logged: at least 25% lower
    "known_geodesic_ratio_ci_upper_max": 1.0,  # and its 95% CI (seeds resampled, 2000 draws) stays under 1
    "skill_change_ci_lower_min": -0.01,        # velocity skill change (flights - logged): its paired 95% CI's lower end
    "real_drift_ratio_max": 1.10,              # median 10 s drift flying its own attitude, flights / logged
    "divergence_increase_max": 0,              # flights diverging with flights - with logged
}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
REGRESSION_BARS = {
    "same_values_max_relative": 1e-9,    # every calibrated value, main's code against this branch's
    "same_flights_max_relative": 1e-9,   # the fin validation's median 30 s heading, pitch and depth errors
}
REGRESSION_HASH = hashlib.sha256(json.dumps(REGRESSION_BARS, sort_keys=True).encode()).hexdigest()[:12]
REMUS = (("CP05MOAS-A6264_R00008", 3), ("CP05MOAS-A6264_R00006", 1))   # (mission, recordings): train, held out
REMUS_NFEV = 20

SMALL_SEEDS = tuple(range(1, 11))
# K-large cut from 5 seeds to 3 on the user's word, for time: 21 and 25 were already fitting, 22 is the next;
# chosen before any K-large score was looked at (PROJECT_STATUS #100 Part 2)
LARGE_SEEDS = (21, 22, 25)
FLIGHT_S, EVERY_S, REPORT_S = 30.0, 10.0, (3, 10, 30)
BOOT = 2000
REAL = {   # row: (data, spec, held-out date: the #100 final-evaluation date, so the fit trains on the rest)
    "R-tank": ("~/strathe_sensor_data/real/rV", S.SPEC_BLUEROV2, ("14-02-2024",)),
    "R-dfki": ("~/strathe_sensor_data/dfki/v", S.SPEC_BLUEROV2, ("02-01-2025",)),
    "R-kth": ("~/strathe_sensor_data/marinarium/k96/v", S.SPEC_BLUEROV2, ("30-10-2025",)),
    "R-uri": ("~/strathe_sensor_data/real/uri_v", "~/strathe_uri_lab_v2/data/alpha_rise_spec.yaml", ("27-03-2026",)),
}
FITS_ONLY = False


def all_rows() -> set:
    return {"K-small", "K-large", *REAL, "R-remus-regression"}


def _sources(n: int) -> list:
    parts = json.load(open(os.path.join(HERE, "partitions_100.json")))["reference"]["final_evaluation"]
    key = lambda f: (f.split("-")[1], int(f.split("run")[1].split(".")[0]))   # noqa: E731
    feb14 = sorted([f for f in parts if "14-02-2024" in f], key=key)
    feb19 = sorted([f for f in parts if "19-02-2024" in f], key=key)
    held = [f for f in feb19 if f.endswith("run1.csv")]
    train = (feb14 + [f for f in feb19 if f not in held])[:n]
    return [os.path.join(S.REFERENCE, f) for f in train + held]


def _dataset(tag: str, n: int, seed: int) -> str:
    root = os.path.join(WORK, "data", tag)
    if not os.path.exists(os.path.join(root, "truth")):
        truth = T.write_truth(seed, os.path.join(WORK, "truths"), upright=True)
        S.truth_dataset(root, _sources(n), truth_path=truth, sensors={**NOISE, "attitude": "own"}, seed=seed)
    return os.path.join(root, "data")


def _fit(tag: str, data: str, mode: str, spec: str = S.SPEC_BLUEROV2, held=HELD, seed: int = 7):
    """The calibration (cached by tag and mode); its folder, or None if it failed."""
    out = os.path.join(WORK, "fits", f"{tag}-{mode}")
    if not os.path.exists(os.path.join(out, "calibrated_parameters.yaml")):
        R._calibrate(data, out, ["--sensors", "velocity", "--attitude", mode, "--seed", str(seed)], nfev=80,
                     spec=os.path.expanduser(spec), held=held)
    return out if os.path.exists(os.path.join(out, "calibrated_parameters.yaml")) else None


def _heldout_runs(data: str, spec: str, held) -> list:
    from data_split import discover_csv_files, split_by_date
    from objective import DatasetConfig, load_run
    from optimizer import load_vehicle_spec
    from run_calibration import spec_torque_reference_offset
    loaded = load_vehicle_spec(os.path.expanduser(spec))
    dc = DatasetConfig(sampling_rate_hz=10.0, torque_reference_offset_m=spec_torque_reference_offset(loaded),
                       actuators=loaded.vehicle.actuators)
    paths, _ = discover_csv_files(data)
    return [load_run(p, dc) for p in split_by_date(paths, heldout_dates=list(held)).heldout_files], loaded.vehicle


def fly_scores(result_dir: str, runs: list, vehicle) -> dict:
    """Every held-out flight, flying the model's own attitude: per report time, the geodesic error (deg), the velocity
    RMSE over the flight so far and that of predicting no motion (per axis), the position drift (m); and diverged."""
    import yaml
    from dynamics_model import CalibrationParameters
    from validation import free_run, geodesic_deg, path_from_velocity
    from scipy.spatial.transform import Rotation
    p = CalibrationParameters(**yaml.safe_load(open(os.path.join(result_dir, "calibrated_parameters.yaml")))["parameters"])
    out = {"run": [], "diverged": [], **{f"geo_{s}": [] for s in REPORT_S}, **{f"vel_{s}": [] for s in REPORT_S},
           **{f"zero_{s}": [] for s in REPORT_S}, **{f"drift_{s}": [] for s in REPORT_S}}
    for ri, run in enumerate(runs):
        n = int(round(FLIGHT_S * run.sample_rate_hz)) + 1
        step = int(round(EVERY_S * run.sample_rate_hz))
        for a in range(0, run.n_samples - n + 1, step):
            out["run"].append(ri)
            got = free_run(p, vehicle, run, a, n, full=True)
            out["diverged"].append(got is None)
            real_v = run.real_nu[a:a + n]
            real_path = path_from_velocity(real_v[:, :3], run.orientation_quat[a:a + n], run.dt)
            for s in REPORT_S:
                k = int(round(s * run.sample_rate_hz))
                if got is None:
                    for key in ("geo", "vel", "zero", "drift"):
                        out[f"{key}_{s}"].append(None)
                    continue
                rpy, vel, _ = got
                q = Rotation.from_euler("xyz", rpy).as_quat()
                out[f"geo_{s}"].append(float(geodesic_deg(q[k], run.orientation_quat[a + k])[0]))
                err = vel[1:k + 1] - real_v[1:k + 1]
                out[f"vel_{s}"].append(np.sqrt(np.nanmean(err ** 2, axis=0)).tolist())
                out[f"zero_{s}"].append(np.sqrt(np.nanmean(real_v[1:k + 1] ** 2, axis=0)).tolist())
                path = path_from_velocity(vel[:, :3], q, run.dt)
                out[f"drift_{s}"].append(float(np.linalg.norm(path[k] - real_path[k])))
    return out


def _scored(tag: str, result_dir: str, runs: list, vehicle) -> dict:
    path = os.path.join(result_dir, "fly_scores.json")
    if not os.path.exists(path):
        json.dump(fly_scores(result_dir, runs, vehicle), open(path, "w"))
    return json.load(open(path))


def _skill(vel, zero) -> float:
    """Velocity skill over one flight: 1 - RMSE / RMSE of no motion, averaged over the axes that moved."""
    v, z = np.asarray(vel, float), np.asarray(zero, float)
    ok = np.isfinite(v) & np.isfinite(z) & (z > 1e-6)
    return float(np.mean(1.0 - v[ok] / z[ok])) if ok.any() else float("nan")


def _paired(a: dict, b: dict, s: int = 10) -> dict:
    """Flights both modes flew: the geodesic errors, skill and drift of each, and the run each came from."""
    keep = [i for i in range(len(a["run"])) if not a["diverged"][i] and not b["diverged"][i]]
    return {"run": [a["run"][i] for i in keep],
            "geo": [(a[f"geo_{s}"][i], b[f"geo_{s}"][i]) for i in keep],
            "skill": [(_skill(a[f"vel_{s}"][i], a[f"zero_{s}"][i]), _skill(b[f"vel_{s}"][i], b[f"zero_{s}"][i]))
                      for i in keep],
            "drift": [(a[f"drift_{s}"][i], b[f"drift_{s}"][i]) for i in keep],
            "diverged": (int(sum(a["diverged"])), int(sum(b["diverged"])))}


def _boot(groups: list, stat, rng) -> tuple:
    """95% CI of stat over the groups (lists of items), the groups resampled with replacement."""
    vals = []
    for _ in range(BOOT):
        pick = [groups[i] for i in rng.integers(0, len(groups), len(groups))]
        vals.append(stat([x for g in pick for x in g]))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def _summary(pairs_by_group: list) -> dict:
    rng = np.random.default_rng(100)
    geo = lambda xs: float(np.median([b for _, b in xs]) / max(np.median([a for a, _ in xs]), 1e-9))   # noqa: E731
    dskill = lambda xs: float(np.nanmean([b - a for a, b in xs]))   # noqa: E731
    dr = lambda xs: float(np.median([b for _, b in xs]) / max(np.median([a for a, _ in xs]), 1e-9))   # noqa: E731
    G = [g["geo"] for g in pairs_by_group]
    K = [g["skill"] for g in pairs_by_group]
    D = [g["drift"] for g in pairs_by_group]
    allg, allk, alld = [x for g in G for x in g], [x for g in K for x in g], [x for g in D for x in g]
    return {"flights": len(allg),
            "geodesic_10s_median_deg": [float(np.median([a for a, _ in allg])), float(np.median([b for _, b in allg]))],
            "geodesic_ratio": geo(allg), "geodesic_ratio_ci": _boot(G, geo, rng),
            "skill_10s": [float(np.nanmean([a for a, _ in allk])), float(np.nanmean([b for _, b in allk]))],
            "skill_change": dskill(allk), "skill_change_ci": _boot(K, dskill, rng),
            "drift_10s_median_m": [float(np.median([a for a, _ in alld])), float(np.median([b for _, b in alld]))],
            "drift_ratio": dr(alld), "drift_ratio_ci": _boot(D, dr, rng),
            "diverged": [sum(g["diverged"][0] for g in pairs_by_group), sum(g["diverged"][1] for g in pairs_by_group)]}


def known(only=None) -> int:
    want = lambda r: not only or r in only   # noqa: E731
    for row, n, seeds in (("K-small", 4, SMALL_SEEDS), ("K-large", 12, LARGE_SEEDS)):
        if not want(row):
            continue
        t0 = time.time()
        groups, failed = [], []
        for s in seeds:
            data = _dataset(f"{row[2:]}-s{s}", n, s)
            dirs = {m: _fit(f"{row[2:]}-s{s}", data, m) for m in MODES}
            if FITS_ONLY:
                continue
            if any(d is None for d in dirs.values()):
                failed.append(s)
                continue
            runs, vehicle = _heldout_runs(data, S.SPEC_BLUEROV2, HELD)
            sc = {m: _scored(f"{row}-s{s}", d, runs, vehicle) for m, d in dirs.items()}
            groups.append(_paired(sc["logged"], sc["flights"]))   # one group per seed: seeds are what's resampled
        if FITS_ONLY:
            continue
        sm = _summary(groups) if groups else {}
        ok = bool(groups) and not failed and sm["geodesic_ratio"] <= BARS["known_geodesic_ratio_max"] \
            and sm["geodesic_ratio_ci"][1] < BARS["known_geodesic_ratio_ci_upper_max"] \
            and sm["skill_change_ci"][0] >= BARS["skill_change_ci_lower_min"] \
            and sm["diverged"][1] - sm["diverged"][0] <= BARS["divergence_increase_max"]
        record(F, row, "attitude", "flights vs logged", f"{len(seeds)} seeds x {n} recordings, own-attitude truth",
               "upright interior known truth, final-evaluation recordings", {"bars": BARS_HASH, **sm, "failed": failed},
               f"10 s geodesic ratio <= {BARS['known_geodesic_ratio_max']} (CI upper < 1), skill change CI lower >= "
               f"{BARS['skill_change_ci_lower_min']}, no more divergences", ok, time.time() - t0)
    return 0


def real(only=None) -> int:
    for row, (data, spec, held) in REAL.items():
        if only and row not in only:
            continue
        t0 = time.time()
        data = os.path.expanduser(data)
        dirs = {m: _fit(row, data, m, spec, held) for m in MODES}
        if FITS_ONLY:
            continue
        if any(d is None for d in dirs.values()):
            record(F, row, "real vehicle", row[2:], "both fits", data, {"bars": BARS_HASH, "failed": True},
                   "both fits", False, time.time() - t0)
            continue
        runs, vehicle = _heldout_runs(data, spec, held)
        sc = {m: _scored(row, d, runs, vehicle) for m, d in dirs.items()}
        pr = _paired(sc["logged"], sc["flights"])
        # resample whole held-out recordings (flights within one are correlated)
        groups = [{"geo": [g for g, r in zip(pr["geo"], pr["run"]) if r == k],
                   "skill": [x for x, r in zip(pr["skill"], pr["run"]) if r == k],
                   "drift": [x for x, r in zip(pr["drift"], pr["run"]) if r == k],
                   "diverged": (0, 0)} for k in sorted(set(pr["run"]))]
        if len(groups) < 2:   # one held-out recording: resample its flights instead
            groups = [{"geo": [g], "skill": [k], "drift": [d], "diverged": (0, 0)}
                      for g, k, d in zip(pr["geo"], pr["skill"], pr["drift"])]
        groups[0]["diverged"] = pr["diverged"]
        sm = _summary(groups)
        ok = sm["skill_change_ci"][0] >= BARS["skill_change_ci_lower_min"] \
            and sm["drift_ratio"] <= BARS["real_drift_ratio_max"] \
            and sm["diverged"][1] - sm["diverged"][0] <= BARS["divergence_increase_max"]
        record(F, row, "real vehicle", row[2:], "flights vs logged, flying its own attitude on held-out recordings",
               data, {"bars": BARS_HASH, **sm, "heldout_recordings": len(runs)},
               f"skill change CI lower >= {BARS['skill_change_ci_lower_min']}, 10 s drift ratio <= "
               f"{BARS['real_drift_ratio_max']}, no more divergences (attitude reported)", ok, time.time() - t0)
    return 0


REMUS_FLAGS = ["--sampling-rate-hz", "1", "--sensors", "velocity"]


def _remus_setup():
    """R-remus-regression's data folder (links to the recordings), spec and held-out dates. Made once: a calibration
    running on them (the other side, run at the same time) never sees them rewritten."""
    import re
    import fin_rows_97 as FR
    import main_baseline_100 as MB
    (train, nt), (held, nh) = REMUS
    root = os.path.join(WORK, "regression")
    files = FR._longest(train, nt) + FR._longest(held, nh)
    data = os.path.join(root, "remus-data")
    have = sorted(os.readlink(os.path.join(data, f)) for f in os.listdir(data)) if os.path.isdir(data) else None
    if have != sorted(files):
        MB.linked_data(data, files)
    dates = sorted({re.search(r"(\d\d-\d\d-\d{4})", f).group(1) for f in FR._longest(held, nh)})
    spec = os.path.join(root, "remus600_spec.yaml")
    if not os.path.exists(spec):
        FR.remus600_spec(spec)
    return data, spec, dates


def remus_side(who: str) -> int:
    """One side of R-remus-regression ("main" or "branch"), so the two can run at the same time; the row then reuses
    both (main_baseline_100.pair's reuse)."""
    import main_baseline_100 as MB
    data, spec, dates = _remus_setup()
    cal, _ = MB.side(who)
    out = os.path.join(WORK, "regression", f"remus-{who}")
    return MB.calibrate(cal, data, spec, out, dates, REMUS_NFEV, REMUS_FLAGS)["exit"]


def remus_regression() -> bool:
    """R-remus-regression (see the docstring)."""
    import fin_rows_97 as FR
    import main_baseline_100 as MB
    t0 = time.time()
    (train, nt), (held, nh) = REMUS
    if not os.path.isdir(os.path.join(FR.PREPARED, train)):
        return record(F, "R-remus-regression", "regression", "remus600", "the prepared OOI logs", "not here",
                      {"bars": REGRESSION_HASH}, "the prepared OOI logs (stress/prepare_ooi_97.py)", False)
    data, spec, dates = _remus_setup()
    r = MB.pair("remus", WORK, data, spec, dates, REMUS_NFEV, REMUS_FLAGS, reuse=True)
    flights = {}
    for who in ("main", "branch"):
        vj = os.path.join(r[who]["dir"], "validation", "validation.json")
        fr = json.load(open(vj))["fin_free_run"]["calibrated"] if os.path.exists(vj) else {}
        flights[who] = {k: (fr.get(k) or {}).get("median") for k in ("heading_deg", "pitch_deg", "depth_m")}
        m = os.path.join(r[who]["dir"], "metrics.json")
        flights[who]["fin_flights"] = (json.load(open(m)).get("fins") or {}).get("flights") if os.path.exists(m) else None
    fd = 0.0
    for k in ("heading_deg", "pitch_deg", "depth_m"):
        a, b = flights["main"][k], flights["branch"][k]
        fd = max(fd, float("inf") if a is None or b is None else abs(a - b) / max(abs(a), abs(b), 1e-12))
    ok = (r["main"]["exit"] == 0 and r["branch"]["exit"] == 0 and not r["names_in_one_only"]
          and r["largest_relative_difference"] <= REGRESSION_BARS["same_values_max_relative"]
          and fd <= REGRESSION_BARS["same_flights_max_relative"] and bool(flights["branch"]["fin_flights"]))
    return record(F, "R-remus-regression", "regression", "remus600", "a fin fit: main's code against this branch's",
                  data, {"bars": REGRESSION_HASH, **r, "flights": flights, "largest_flight_difference": fd},
                  f"every value and the 30 s fin errors within {REGRESSION_BARS['same_values_max_relative']:g}",
                  ok, time.time() - t0)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        print("\n".join(sorted(all_rows())))
        sys.exit(0)
    os.makedirs(WORK, exist_ok=True)
    if cmd == "fits":
        FITS_ONLY = True
        record = lambda *a, **k: None   # noqa: E731  (nothing is recorded in fits-only mode)
        {"known": known, "real": real}[sys.argv[2]](sys.argv[3:] or None)
        sys.exit(0)
    if cmd == "regression-side":   # run_100b.py regression-side main|branch: one side of R-remus-regression
        sys.exit(remus_side(sys.argv[2]))
    picked = [r for r in sys.argv[2:] if r != "R-remus-regression"]   # naming only it runs nothing else
    if cmd in ("known", "all") and (picked or len(sys.argv) < 3):
        known(picked or None)
    if cmd in ("real", "all") and (picked or len(sys.argv) < 3):
        real(picked or None)
    if cmd in ("regression", "all") and (len(sys.argv) < 3 or "R-remus-regression" in sys.argv[2:]):
        remus_regression()
    sys.exit(0)
