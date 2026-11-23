#!/usr/bin/env python3
"""
#100 Part 1's proof: identifiability-aware calibration (identifiability.py, optimizer.spec_priors, run_calibration.
prior_stage). Bars (BARS, hashed) were committed before any row ran; results carry the hash.

    python stress/run_100a.py list | known | real | all
    python stress/run_100a.py profile [rows]           # the profile-likelihood rows (hours; not part of `all`)
    python stress/run_100a.py priors [rows]            # K-prior-tight, K-prior-loose (hours; not part of `all`)
    python stress/run_100a.py fits known | real [rows]   # only the calibrations (no labels, no rows): they don't depend
                                                    # on identifiability.py, so they can run before its floor is set

Known truth: stress/synthetic_100.interior_truth (every parameter inside its limits, a seed-fixed change per truth seed),
DVL 0.02 m/s and gyro 0.003 rad/s noise, from the #100 FINAL-EVALUATION recordings (stress/partitions_100.json): the
interval method and the label floor were chosen on the calibration partition (#100 Part 0, m0/), so this is their
first look at these recordings. Small: 4 recordings of 14 Feb; large: 12 (14 Feb and 19 Feb); 19-02-2024-run1
held out for each fit's own check. Each fit is `strathe calibrate --sensors velocity` (run_96._calibrate), then
automated_identifiability_report.identifiability_for_result (the step calibrate runs).

Rows:
  K-cover-small, K-cover-large   the truth inside the 95% interval: coverage with a Clopper-Pearson CI
  K-labels                       label accuracy: of the values labelled identified, the share recovered within it
  K-not-seen                     sideways still (no sway force, roll or yaw torque, level roll: v, p, r exactly 0):
                                 the sway, roll and yaw values labelled not seen, weak or at a limit
  K-prior-right                  a right, tight prior on Ieff_yaw and cg_cb_offset_z: their intervals narrow
  K-prior-wrong                  a wrong, loose prior on the same two: the other identified values barely move
  K-noise-off                    no sensor noise: every value off its limits recovered
  K-not-converged                a fit stopped after 3 evaluations: labels, no intervals
  R-tank, R-dfki, R-kth, R-uri   real vehicles: the labels from two fits (seeds 7, 8) agree
  K-profile, R-profile-tank      the profile likelihood (profile_likelihood.py) of the plan's values (yaw, roll and
                                 pitch damping, net buoyancy, CG offset) on two small known-truth fits and the tank's
                                 seed-7 fit: does the interval's straight-line approximation hold? Added 21 Nov, after
                                 the other rows' fits ran but before any row ran; bars PROFILE_BARS, own hash
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

import numpy as np
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.dirname(HERE)
sys.path[:0] = [HERE, CAL]
os.chdir(CAL)

import run_96 as R          # noqa: E402
import synthetic_96 as S    # noqa: E402
import synthetic_100 as T    # noqa: E402
from common import record   # noqa: E402

F = "100a"
WORK = os.path.expanduser("~/strathe_sensor_data/r100a")
NOISE = {"dvl": {"noise": 0.02}, "gyro": {"noise": 0.003}}
HELD = ("19-02-2024",)
PRIORED = ("Ieff_yaw", "cg_cb_offset_z")
# Sideways still (synthetic_96 lateral_still), these shape only v, p and r, which stay exactly 0. (turn_scale 0 does
# NOT hide the yaw values: teacher-forced truth's coupling still drives r at ~1 rad/s; #100 Part 1 tuning, m0/tune.)
LATERAL = ("Yv", "Yvv", "Yv_dot", "Kp", "Kpp", "Ieff_roll", "Nr", "Nrr", "Ieff_yaw")

BARS = {
    "coverage_min": 0.90,                  # truth inside the 95% interval, over every interval of every seed
    "coverage_ci_upper_min": 0.95,         # and the Clopper-Pearson 95% CI of that coverage reaches 95%
    "label_accuracy_min": 0.90,            # labelled identified: recovered within its interval
    "not_seen_share_min": 0.95,            # sideways still: LATERAL labelled not seen, weak or at a limit
    "prior_right_sigma_share_of_range": 0.0005,   # the right prior's sigma (tighter than the data's ~0.1-0.2%)
    "prior_right_width_ratio_max": 1.0,    # its values' median interval width with the prior / without
    "prior_wrong_offset_share_of_range": 0.3,     # the wrong prior: truth + this x range (clipped inside the limits)
    "prior_wrong_sigma_share_of_range": 1.0,      # loose
    "prior_wrong_move_max_halfwidths": 1.0,       # the other identified values move under one interval half-width
    "noise_off_error_max_share_of_range": 1e-3,
    "real_label_agreement_min": 0.80,      # two fits of a real vehicle give the same label to this share of values
}
BARS_HASH = hashlib.sha256(json.dumps(BARS, sort_keys=True).encode()).hexdigest()[:12]
PROFILE_BARS = {   # K-profile and R-profile-tank, committed before either ran
    "agree_tolerance": 0.25,       # a side agrees when the profile ends within 25% of the interval's half-width
    "known_agree_share_min": 0.75,  # known truth: sides that agree, over every profiled value's two sides, both seeds
    "lower_by_share_max": 1e-3,    # no refit's cost more than 0.1% under the reference: the fit is at its minimum
}
PROFILE_HASH = hashlib.sha256(json.dumps(PROFILE_BARS, sort_keys=True).encode()).hexdigest()[:12]
PRIOR2_BARS = {   # K-prior-tight and K-prior-loose (23 Nov), committed before either ran; K-prior-right and K-prior-wrong
    # were scored on code whose fit under-weighed priors and whose intervals left them out, so they say little
    "tight_sigma_in_data_se": 0.5,           # the measurement is twice as precise as the data's own interval
    "tight_median_width_ratio_max": 0.6,     # interval with / without (theory: 1/sqrt(1 + 4) = 0.447)
    "tight_every_width_ratio_max": 1.0,
    "tight_truth_inside_min": 8,             # of the 10 intervals (95% each: 8 or more has probability 0.988)
    "tight_move_error_max": 0.25,            # median |share moved toward the measurement - 0.8| (theory: 1/(1 + 0.25))
    "loose_move_max_halfwidths": 1.0,        # as K-prior-wrong: the other identified values
}
PRIOR2_HASH = hashlib.sha256(json.dumps(PRIOR2_BARS, sort_keys=True).encode()).hexdigest()[:12]
PRIOR2_TIGHT_SEEDS = (1, 2, 4, 5, 6)   # not 3: its base fit ended at 18x the others' cost (known before these bars)
PRIOR2_LOOSE_SEEDS = (1, 2)
PRIOR2_ROWS = ("K-prior-tight", "K-prior-loose")
PROFILE_SEEDS = (1, 2)             # small known-truth fits
PROFILE_WORKERS = 2

SMALL_SEEDS = tuple(range(1, 21))
LARGE_SEEDS = tuple(range(21, 31))
NOT_SEEN_SEEDS = (41, 42, 43)
PRIOR_SEEDS = (1, 2, 3, 4, 5)          # the small fits' own data, refitted with a prior
NOISE_OFF_SEEDS = (51, 52, 53)
REAL = {   # row: (data, spec, held-out date: the #100 final-evaluation date, so the fit trains on the rest)
    "R-tank": ("~/strathe_sensor_data/real/rV", S.SPEC_BLUEROV2, ("14-02-2024",)),
    "R-dfki": ("~/strathe_sensor_data/dfki/v", S.SPEC_BLUEROV2, ("02-01-2025",)),
    "R-kth": ("~/strathe_sensor_data/marinarium/k96/v", S.SPEC_BLUEROV2, ("30-10-2025",)),
    "R-uri": ("~/strathe_sensor_data/real/uri_v", "~/strathe_uri_lab_v2/data/alpha_rise_spec.yaml", ("27-03-2026",)),
}


def all_rows() -> set:
    return {"K-cover-small", "K-cover-large", "K-labels", "K-not-seen", "K-prior-right", "K-prior-wrong",
            "K-noise-off", "K-not-converged", *REAL, *PROFILE_ROWS, *PRIOR2_ROWS}


PROFILE_ROWS = ("K-profile", "R-profile-tank")


def _sources(n: int) -> list:
    parts = json.load(open(os.path.join(HERE, "partitions_100.json")))["reference"]["final_evaluation"]
    key = lambda f: (f.split("-")[1], int(f.split("run")[1].split(".")[0]))   # noqa: E731
    feb14 = sorted([f for f in parts if "14-02-2024" in f], key=key)
    feb19 = sorted([f for f in parts if "19-02-2024" in f], key=key)
    held = [f for f in feb19 if f.endswith("run1.csv")]
    train = (feb14 + [f for f in feb19 if f not in held])[:n]
    return [os.path.join(S.REFERENCE, f) for f in train + held]


def _truth(seed: int) -> str:
    return T.write_truth(seed, os.path.join(WORK, "truths"))


def _dataset(tag: str, n: int, seed: int, sensors=None) -> str:
    root = os.path.join(WORK, "data", tag)
    if not os.path.exists(os.path.join(root, "truth")):
        S.truth_dataset(root, _sources(n), truth_path=_truth(seed), sensors=NOISE if sensors is None else sensors,
                        seed=seed)
    return os.path.join(root, "data")


def _spec_with_priors(tag: str, priors: dict) -> str:
    raw = yaml.safe_load(open(S.SPEC_BLUEROV2, encoding="utf-8"))
    raw["priors"] = priors
    path = os.path.join(WORK, "specs", f"{tag}.yaml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    yaml.safe_dump(raw, open(path, "w", encoding="utf-8"), sort_keys=False)
    return path


def _fit_and_ident(tag: str, data: str, spec: str = S.SPEC_BLUEROV2, nfev: int = 80, held=HELD, flags=None) -> dict:
    """The fit and its identifiability report (cached by tag)."""
    from automated_identifiability_report import identifiability_for_result
    out = os.path.join(WORK, "fits", tag)
    path = os.path.join(out, "identifiability_report.json")
    if os.path.exists(path):
        return json.load(open(path))
    if not os.path.exists(os.path.join(out, "calibrated_parameters.yaml")):
        R._calibrate(data, out, list(flags or ["--sensors", "velocity"]), nfev=nfev, spec=os.path.expanduser(spec),
                     held=held)
    if FITS_ONLY:   # `fits`: the same calls known() and real() make, stopped before any label
        return {"failed": True, "fits_only": True}
    if not os.path.exists(os.path.join(out, "calibrated_parameters.yaml")):
        return {"failed": True}
    return identifiability_for_result(out, data, os.path.expanduser(spec), workers=1, output=path)


FITS_ONLY = False


def _cp(k: int, n: int) -> tuple:
    from scipy.stats import beta
    return (float(beta.ppf(.025, k, n - k + 1)) if k else 0.0, float(beta.ppf(.975, k + 1, n - k)) if k < n else 1.0)


def _scored(reports: list) -> dict:
    """(hits, intervals, identified hits, identified count) over (report, truth seed) pairs."""
    hit = n = ih = idn = 0
    for rep, seed in reports:
        if rep.get("failed"):
            continue
        truth = T.interior_truth(seed)
        for name, p in rep["parameters"].items():
            ci = p.get("ci95")
            if not ci:
                continue
            inside = ci[0] <= getattr(truth, name) <= ci[1]
            n += 1
            hit += inside
            if p["label"] == "identified":
                idn += 1
                ih += inside
    return {"hits": hit, "intervals": n, "identified_hits": ih, "identified": idn}


def known(only=None) -> int:
    want = lambda r: not only or any(r == o or r.startswith(o) for o in only)   # noqa: E731
    small = {s: _fit_and_ident(f"small-s{s}", _dataset(f"small-s{s}", 4, s)) for s in SMALL_SEEDS} \
        if want("K-cover-small") or want("K-labels") or want("K-prior") else {}
    large = {s: _fit_and_ident(f"large-s{s}", _dataset(f"large-s{s}", 12, s)) for s in LARGE_SEEDS} \
        if want("K-cover-large") or want("K-labels") else {}
    for row, fits in (("K-cover-small", small), ("K-cover-large", large)):
        if not want(row) or not fits:
            continue
        sc = _scored([(r, s) for s, r in fits.items()])
        lo, hi = _cp(sc["hits"], sc["intervals"])
        cov = sc["hits"] / max(sc["intervals"], 1)
        ok = cov >= BARS["coverage_min"] and hi >= BARS["coverage_ci_upper_min"]
        record(F, row, "coverage", len(fits), f"{len(fits)} seeds, the truth inside each 95% interval",
               "interior known truth, final-evaluation recordings", {"bars": BARS_HASH, **sc, "coverage": cov,
                                                                       "ci95": [lo, hi]},
               f"coverage >= {BARS['coverage_min']}, its CI's upper end >= {BARS['coverage_ci_upper_min']}", ok)
    if want("K-labels") and small and large:
        sc = _scored([(r, s) for s, r in {**small, **large}.items()])
        acc = sc["identified_hits"] / max(sc["identified"], 1)
        record(F, "K-labels", "label accuracy", sc["identified"], "labelled identified: recovered within its interval",
               "both known-truth sets", {"bars": BARS_HASH, **sc, "accuracy": acc},
               f">= {BARS['label_accuracy_min']}", acc >= BARS["label_accuracy_min"])
    if want("K-not-seen"):
        t0 = time.time()
        reps = [_fit_and_ident(f"still-s{s}", _dataset(f"still-s{s}", 4, s, {**NOISE, "lateral_still": True}))
                for s in NOT_SEEN_SEEDS]
        labels = [r["parameters"][n]["label"] for r in reps if not r.get("failed")
                  for n in LATERAL if n in r["parameters"]]
        share = sum(lb in ("not seen", "weak", "at a limit") for lb in labels) / max(len(labels), 1)
        exact = sum(lb == "not seen" for lb in labels) / max(len(labels), 1)
        record(F, "K-not-seen", "sideways still", len(reps), "v, p, r exactly 0: the sway, roll and yaw values "
               "can't be seen", "interior known truth", {"bars": BARS_HASH, "labels": labels, "share": share,
                                                          "share_not_seen_exactly": exact},
               f"{', '.join(LATERAL)} labelled not seen, weak or at a limit in >= {BARS['not_seen_share_min']:.0%}",
               share >= BARS["not_seen_share_min"], time.time() - t0)
    for kind in ("right", "wrong"):
        row = f"K-prior-{kind}"
        if not want(row):
            continue
        t0 = time.time()
        from optimizer import load_vehicle_spec
        flat = load_vehicle_spec(S.SPEC_BLUEROV2).flat_calibration_targets
        out, ok = {}, True
        for s in PRIOR_SEEDS:
            truth = T.interior_truth(s)
            pri = {}
            for n in PRIORED:
                lo_b, hi_b = flat[n]["bounds"]
                rg = hi_b - lo_b
                if kind == "right":
                    pri[n] = {"value": float(getattr(truth, n)), "sigma": BARS["prior_right_sigma_share_of_range"] * rg,
                              "source": "#100 proof: the known truth"}
                else:
                    v = float(np.clip(getattr(truth, n) + BARS["prior_wrong_offset_share_of_range"] * rg,
                                      lo_b + 0.01 * rg, hi_b - 0.01 * rg))
                    pri[n] = {"value": v, "sigma": BARS["prior_wrong_sigma_share_of_range"] * rg,
                              "source": "#100 proof: deliberately wrong"}
            base = small[s]
            withp = _fit_and_ident(f"prior-{kind}-s{s}", _dataset(f"small-s{s}", 4, s), _spec_with_priors(f"{kind}-s{s}", pri))
            if base.get("failed") or withp.get("failed"):
                ok = False
                out[s] = "failed"
                continue
            if kind == "right":
                ratios = []
                for n in PRIORED:
                    a, b = base["parameters"][n].get("ci95"), withp["parameters"][n].get("ci95")
                    if a and b:
                        ratios.append((b[1] - b[0]) / (a[1] - a[0]))
                out[s] = {"width_ratios": ratios}
            else:
                moves = []
                for n, p in base["parameters"].items():
                    if n in PRIORED or p["label"] != "identified" or not p.get("ci95"):
                        continue
                    half = (p["ci95"][1] - p["ci95"][0]) / 2
                    moves.append(abs(withp["parameters"][n]["value"] - p["value"]) / max(half, 1e-15))
                out[s] = {"moves_in_halfwidths": moves}
        if kind == "right":
            allr = [x for v in out.values() if isinstance(v, dict) for x in v["width_ratios"]]
            med = float(np.median(allr)) if allr else float("inf")
            ok = ok and med < BARS["prior_right_width_ratio_max"]
            nums, expect = {"median_width_ratio": med, "by_seed": out}, f"median width ratio < {BARS['prior_right_width_ratio_max']}"
        else:
            allm = [x for v in out.values() if isinstance(v, dict) for x in v["moves_in_halfwidths"]]
            worst = float(max(allm)) if allm else float("inf")
            ok = ok and worst < BARS["prior_wrong_move_max_halfwidths"]
            nums, expect = {"worst_move_halfwidths": worst, "by_seed": out}, f"every other identified value moves < {BARS['prior_wrong_move_max_halfwidths']} half-width"
        record(F, row, "prior", kind, f"a {kind} prior on {', '.join(PRIORED)}", "interior known truth",
               {"bars": BARS_HASH, **nums}, expect, ok, time.time() - t0)
    if want("K-noise-off"):
        t0 = time.time()
        worst = 0.0
        from optimizer import load_vehicle_spec, parameter_bounds
        lb, ub = parameter_bounds(load_vehicle_spec(S.SPEC_BLUEROV2))
        for s in NOISE_OFF_SEEDS:
            # perfect sensors: a DVL and gyro reading the truth exactly (the first version passed {}, no sensors at
            # all, so the fits had no velocity and failed; fixed before this row ran)
            rep = _fit_and_ident(f"noiseoff-s{s}", _dataset(f"noiseoff-s{s}", 4, s, {"dvl": {}, "gyro": {}}))
            if rep.get("failed"):   # a fit that failed recovers nothing: the row fails (it used to read as worst 0)
                worst = float("inf")
                continue
            truth = T.interior_truth(s)
            names = truth.param_names
            for n, p in rep.get("parameters", {}).items():
                if p["label"] == "at a limit":
                    continue
                i = names.index(n)
                worst = max(worst, abs(p["value"] - getattr(truth, n)) / (ub[i] - lb[i]))
        record(F, "K-noise-off", "sensor noise", "none", "perfect sensors: every value off its limits recovered",
               "interior known truth", {"bars": BARS_HASH, "worst_error_share_of_range": worst},
               f"<= {BARS['noise_off_error_max_share_of_range']}", worst <= BARS["noise_off_error_max_share_of_range"],
               time.time() - t0)
    if want("K-not-converged"):
        t0 = time.time()
        rep = _fit_and_ident("notconv-s1", _dataset("small-s1", 4, 1), nfev=3)
        no_ci = not rep.get("failed") and not any("ci95" in p for p in rep["parameters"].values())
        conv = (rep.get("method") or {}).get("converged")
        record(F, "K-not-converged", "fit budget", 3, "a fit stopped early: labels, no intervals", "interior known truth",
               {"bars": BARS_HASH, "converged": conv, "no_intervals": no_ci}, "converged False and no interval",
               conv is False and no_ci, time.time() - t0)
    return 0


def real(only=None) -> int:
    for row, (data, spec, held) in REAL.items():
        if only and not any(row == o or row.startswith(o) for o in only):
            continue
        t0 = time.time()
        data = os.path.expanduser(data)
        reps = [_fit_and_ident(f"{row}-seed{sd}", data, spec, held=held,
                               flags=["--sensors", "velocity", "--seed", str(sd)]) for sd in (7, 8)]
        if any(r.get("failed") for r in reps):
            record(F, row, "real vehicle", row[2:], "two fits' labels", data, {"bars": BARS_HASH, "failed": True},
                   "both fits", False, time.time() - t0)
            continue
        a, b = (r["parameters"] for r in reps)
        same = [n for n in a if a[n]["label"] == b[n]["label"]]
        share = len(same) / max(len(a), 1)
        record(F, row, "real vehicle", row[2:], "two fits (seeds 7, 8): the same label", data,
               {"bars": BARS_HASH, "agreement": share, "labels": {n: [a[n]["label"], b[n]["label"]] for n in a}},
               f">= {BARS['real_label_agreement_min']}", share >= BARS["real_label_agreement_min"], time.time() - t0)
    return 0


def _profiled(tag: str, data: str, spec: str, rep: dict) -> dict:
    """profile_likelihood.profile of a fit (cached in its folder)."""
    import profile_likelihood as PL
    out = os.path.join(WORK, "fits", tag)
    path = os.path.join(out, "profile_report.json")
    if os.path.exists(path):
        return json.load(open(path))
    if rep.get("failed"):
        return {"failed": True}
    return PL.profile(out, data, os.path.expanduser(spec), workers=PROFILE_WORKERS, output=path,
                      log=lambda m: print(f"[{tag}] {m}", flush=True))


def _sides(prof: dict) -> list:
    """(value, side, end as a ratio of the half-width or 'beyond') for every profiled value's two sides."""
    return [(n, s, (p.get("ends") or {}).get(s)) for n, p in prof["parameters"].items() for s in ("low", "high")]


def priors2_rows(only=None) -> int:
    """K-prior-tight and K-prior-loose: the prior rows after the weighting and the covariance were fixed (23 Nov)."""
    from optimizer import load_vehicle_spec
    flat = load_vehicle_spec(S.SPEC_BLUEROV2).flat_calibration_targets
    B = PRIOR2_BARS
    rng_of = {n: flat[n]["bounds"][1] - flat[n]["bounds"][0] for n in PRIORED}
    half = lambda p: (p["ci95"][1] - p["ci95"][0]) / 2   # noqa: E731
    if not only or "K-prior-tight" in only:
        t0, out, ok = time.time(), {}, True
        for s in PRIOR2_TIGHT_SEEDS:
            truth = T.interior_truth(s)
            base = json.load(open(os.path.join(WORK, "fits", f"small-s{s}", "identifiability_report.json")))["parameters"]
            g = np.random.default_rng([100, s])
            pri = {}
            for n in PRIORED:
                sg = B["tight_sigma_in_data_se"] * base[n]["se"]
                lo, hi = flat[n]["bounds"]
                pri[n] = {"value": float(np.clip(getattr(truth, n) + sg * g.normal(), lo, hi)), "sigma": float(sg),
                          "source": "#100 proof: the known truth, with the measurement's own error"}
            w = _fit_and_ident(f"prior-tight-s{s}", _dataset(f"small-s{s}", 4, s), _spec_with_priors(f"tight-s{s}", pri))
            if w.get("failed"):
                ok, out[s] = False, "failed"
                continue
            out[s] = {}
            for n in PRIORED:
                a, b = base[n], w["parameters"][n]
                if not a.get("ci95") or not b.get("ci95"):
                    ok, out[s][n] = False, "no interval"
                    continue
                gap = a["value"] - pri[n]["value"]
                out[s][n] = {"width_ratio": half(b) / half(a), "share_moved": (a["value"] - b["value"]) / gap,
                             "gap_in_data_se": gap / a["se"], "truth_inside": b["ci95"][0] <= getattr(truth, n) <= b["ci95"][1],
                             "label": [a["label"], b["label"]]}
        rows = [v for d in out.values() if isinstance(d, dict) for v in d.values() if isinstance(v, dict)]
        med = float(np.median([r["width_ratio"] for r in rows])) if rows else float("inf")
        worst = max((r["width_ratio"] for r in rows), default=float("inf"))
        inside = sum(r["truth_inside"] for r in rows)
        move = float(np.median([abs(r["share_moved"] - 1 / (1 + B["tight_sigma_in_data_se"] ** 2)) for r in rows])) if rows else float("inf")
        ok = bool(ok and med <= B["tight_median_width_ratio_max"] and worst < B["tight_every_width_ratio_max"]
                  and inside >= B["tight_truth_inside_min"] and move <= B["tight_move_error_max"])
        record(F, "K-prior-tight", "prior", "measured", f"a measurement twice as precise as the data, of {', '.join(PRIORED)}",
               "interior known truth", {"bars": PRIOR2_HASH, "median_width_ratio": med, "worst_width_ratio": worst,
                                         "truth_inside": f"{inside}/{len(rows)}", "median_move_error": move, "by_seed": out},
               f"median width ratio <= {B['tight_median_width_ratio_max']}, each < 1; truth inside >= "
               f"{B['tight_truth_inside_min']} of 10; moves as weighted within {B['tight_move_error_max']}", ok, time.time() - t0)
    if not only or "K-prior-loose" in only:
        t0, out, ok = time.time(), {}, True
        for s in PRIOR2_LOOSE_SEEDS:
            truth = T.interior_truth(s)
            base = json.load(open(os.path.join(WORK, "fits", f"small-s{s}", "identifiability_report.json")))["parameters"]
            pri = {}
            for n in PRIORED:
                lo, hi = flat[n]["bounds"]
                pri[n] = {"value": float(np.clip(getattr(truth, n) + BARS["prior_wrong_offset_share_of_range"] * rng_of[n],
                                                 lo + 0.01 * rng_of[n], hi - 0.01 * rng_of[n])),
                          "sigma": BARS["prior_wrong_sigma_share_of_range"] * rng_of[n], "source": "#100 proof: deliberately wrong"}
            w = _fit_and_ident(f"prior-loose-s{s}", _dataset(f"small-s{s}", 4, s), _spec_with_priors(f"loose-s{s}", pri))
            if w.get("failed"):
                ok, out[s] = False, "failed"
                continue
            out[s] = [abs(w["parameters"][n]["value"] - p["value"]) / max(half(p), 1e-15) for n, p in base.items()
                      if n not in PRIORED and p["label"] == "identified" and p.get("ci95")]
        worst = max((x for v in out.values() if isinstance(v, list) for x in v), default=float("inf"))
        ok = bool(ok and worst < B["loose_move_max_halfwidths"])
        record(F, "K-prior-loose", "prior", "wrong", f"a wrong, loose prior on {', '.join(PRIORED)}, as weighed now",
               "interior known truth", {"bars": PRIOR2_HASH, "worst_move_halfwidths": worst, "by_seed": out},
               f"every other identified value moves < {B['loose_move_max_halfwidths']} half-width", ok, time.time() - t0)
    return 0


def profile_rows(only=None) -> int:
    want = lambda r: not only or r in only   # noqa: E731
    tol, low_max = PROFILE_BARS["agree_tolerance"], PROFILE_BARS["lower_by_share_max"]
    agrees = lambda e: isinstance(e, float) and abs(e - 1.0) <= tol   # noqa: E731
    if want("K-profile"):
        t0 = time.time()
        by_seed, sides, lowest, covered = {}, [], 0.0, []
        for s in PROFILE_SEEDS:
            tag = f"small-s{s}"
            data = _dataset(tag, 4, s)
            prof = _profiled(tag, data, S.SPEC_BLUEROV2, _fit_and_ident(tag, data))
            if prof.get("failed"):
                by_seed[s] = "failed"
                continue
            truth = T.interior_truth(s)
            sides += _sides(prof)
            lowest = max([lowest] + [p["lower_by_share"] for p in prof["parameters"].values()])
            covered += [bool(p["ci95"][0] <= getattr(truth, n) <= p["ci95"][1])
                        for n, p in prof["parameters"].items() if p.get("ci95")]
            by_seed[s] = {n: {"ends": p.get("ends"), "lower_by_share": p["lower_by_share"], "label": p["label"]}
                          for n, p in prof["parameters"].items()}
            by_seed[s]["skipped"] = prof["skipped"]
        share = sum(agrees(e) for _, _, e in sides) / max(len(sides), 1)
        ok = bool(sides) and "failed" not in by_seed.values() and share >= PROFILE_BARS["known_agree_share_min"] \
            and lowest <= low_max
        record(F, "K-profile", "profile", len(sides), "the profile against the 95% interval, side by side",
               "interior known truth", {"bars": PROFILE_HASH, "agree_share": share, "worst_lower_by_share": lowest,
                                        "truth_inside_profile_interval": f"{sum(covered)}/{len(covered)}",
                                        "by_seed": by_seed},
               f"sides within {tol:.0%} of the half-width >= {PROFILE_BARS['known_agree_share_min']:.0%}; no refit "
               f"more than {low_max:.1%} under the reference", ok, time.time() - t0)
    if want("R-profile-tank"):
        t0 = time.time()
        data, spec, held = REAL["R-tank"]
        data = os.path.expanduser(data)
        tag = "R-tank-seed7"
        prof = _profiled(tag, data, spec, _fit_and_ident(tag, data, spec, held=held,
                                                         flags=["--sensors", "velocity", "--seed", "7"]))
        if prof.get("failed"):
            record(F, "R-profile-tank", "profile", "tank", "the profile of the tank's fit", data,
                   {"bars": PROFILE_HASH, "failed": True}, "the fit", False, time.time() - t0)
        else:
            lowest = max([0.0] + [p["lower_by_share"] for p in prof["parameters"].values()])
            sides = _sides(prof)
            record(F, "R-profile-tank", "profile", "tank", "the profile of the tank's seed-7 fit (sides reported)",
                   data, {"bars": PROFILE_HASH, "worst_lower_by_share": lowest,
                          "agree_share": sum(agrees(e) for _, _, e in sides) / max(len(sides), 1),
                          "ends": {n: p.get("ends") for n, p in prof["parameters"].items()},
                          "skipped": prof["skipped"]},
                   f"no refit more than {low_max:.1%} under the reference (the fit is at its minimum)",
                   bool(prof["parameters"]) and lowest <= low_max, time.time() - t0)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        print("\n".join(sorted(all_rows())))
        sys.exit(0)
    os.makedirs(WORK, exist_ok=True)
    if cmd == "fits":
        FITS_ONLY = True
        record = lambda *a, **k: None   # noqa: E731  (nothing is recorded in fits-only mode)
        {"known": known, "real": real}[sys.argv[2]](sys.argv[3:] or None)   # rows to fit for, or all
        sys.exit(0)
    if cmd in ("known", "all"):
        known(sys.argv[2:] or None)
    if cmd in ("real", "all"):
        real(sys.argv[2:] or None)
    if cmd == "priors":
        priors2_rows(sys.argv[2:] or None)
    if cmd == "profile":
        profile_rows(sys.argv[2:] or None)
    sys.exit(0)
