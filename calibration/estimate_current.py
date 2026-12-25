#!/usr/bin/env python3
"""
estimate_current.py -- estimate the water current each open-water recording
was made in, from the logs themselves.

    python estimate_current.py --data-dir <logs> [--params calibrated_parameters.yaml] \
        [--spec vehicle_spec.yaml] [--sampling-rate-hz 10] [--out <logs>/currents.csv]
    (or: python strathe.py estimate-current --data <logs>; or let
     `strathe calibrate --estimate-current` do it as part of calibrating)

Why: a calibration assumes it knows the water the vehicle moved through. A
current it doesn't know about shows up as unexplained error and skews every
drag value (PROJECT_STATUS.md #55). Most labs don't have an ADCP reading for
each dive; this recovers the current from how the vehicle actually moved
under its logged thrust.

How: for each recording, the constant current (north, east, down; m/s, in
the logs' world frame) that makes the vehicle model's short-term (3 s)
predictions best match the logged velocities. The model is your calibration
(--params) or, without one, the vehicle description's defaults; an
uncalibrated model gives rougher currents, which is why
`strathe calibrate --estimate-current` alternates: calibrate, estimate the
currents with that calibration, calibrate again with them.

Checks it reports for each recording, in plain words:
  - whether the vehicle model was a calibration or the rough defaults (a
    drag error along the vehicle's path looks just like a current)
  - how much of the model's error the current explains (information)
  - whether the current looks constant: it is also estimated separately on
    the first and second half of the recording; if the two disagree by more
    than max(5 cm/s, 30% of the speed), the current changed during the
    recording (or the model can't separate it from drag), and the estimate
    should be treated with care
  - how much the vehicle turned: a vehicle that holds one heading can't tell
    a current from a drag error along that heading

Writes currents.csv (file, vx_mps, vy_mps, vz_mps, ...; calibration reads it
automatically when it sits in the logs folder) and current_estimates.md.
Limit: one constant current per recording. A current that changes within a
recording, or varies from place to place, isn't modelled.

--by-depth M: a deep dive goes through water that moves differently at each
depth. Instead of one current per recording, this fits one horizontal current
every M metres of depth (straight lines between), shared by all of a session's
recordings, and writes it to currents.csv with a depth_m column. It needs a
depth sensor, and headings that differ at each depth to separate the current
from drag: each depth's standard error says how well it's pinned down.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Optional

import numpy as np
import pandas as pd

CHANGE_ABS_MPS = 0.05
CHANGE_REL = 0.30
MIN_TURN_DEG = 90.0
WINDOW_S = 3.0


def _fit(run, params, vehicle, horizon, scales, c0=None):
    from scipy.optimize import least_squares
    from objective import residuals_for_run, run_with_current

    def f(c):
        return residuals_for_run(params, run_with_current(run, c), vehicle, scales, True, None, horizon)
    r = least_squares(f, np.zeros(3) if c0 is None else c0, bounds=(-3.0, 3.0), method="trf", x_scale=0.1,
                      diff_step=1e-3, max_nfev=60)
    return r.x, float(np.sqrt(np.mean(r.fun ** 2)))


def _half(run, a, b):
    from dataclasses import replace
    if run.channels is not None:   # the sensor suite (#96): its channels and window starts go with it
        from measurements import slice_run
        return replace(slice_run(run, a, b), current_body=None)
    return replace(run, forces_torques=run.forces_torques[a:b], roll_pitch=run.roll_pitch[a:b],
                   real_nu=run.real_nu[a:b], nu0=run.real_nu[a].copy(), current_body=None,
                   orientation_quat=run.orientation_quat[a:b],
                   controls=None if run.controls is None else run.controls[a:b])


def estimate_run(job) -> dict:
    """job: (filepath, params_vector, vehicle, dataset_config). One recording's current and its checks. A recording on
    which these parameters make the simulation blow up gets no current (still water, flagged `unstable`) instead of
    stopping every other recording's estimate and the calibration around it (PROJECT_STATUS.md #76)."""
    try:
        with np.errstate(over="ignore", invalid="ignore"):  # an unstable recording is reported below, not as warnings
            return _estimate_run(job)
    except FloatingPointError as e:
        return {"file": os.path.basename(job[0]), "vx_mps": 0.0, "vy_mps": 0.0, "vz_mps": 0.0, "speed_mps": 0.0,
                "direction_deg": 0.0, "first_half": None, "second_half": None, "half_difference_mps": None,
                "looks_constant": None, "heading_range_deg": 0.0, "error_explained_pct": 0.0,
                "error_still_water": None, "error_with_current": None, "samples": None, "unstable": str(e)[:200]}


def _estimate_run(job) -> dict:
    import os as _os
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        _os.environ[var] = "1"
    from scipy.spatial.transform import Rotation
    from dynamics_model import CalibrationParameters
    from objective import compute_zero_baseline_scales, load_run, residuals_for_run
    path, pvec, vehicle, dc = job
    params = CalibrationParameters.from_vector(pvec)
    run = load_run(path, dc)
    horizon = max(2, int(round(WINDOW_S * run.sample_rate_hz)))
    if run.channels is not None:
        # the sensor suite (#96): windows start from the smoother's velocity with these parameters, each sensor scaled
        # by its own still RMS. A position fix or a bottom-lock DVL measures motion over ground: the current shows
        import measurements as ms
        import state_smoother as sm
        sigma, _ = sm.choose_accel_sigma([run], params, vehicle, dc.sensor_noise)
        sm.set_anchors([run], params, vehicle, sigma, dc.sensor_noise)
        run.sensor_scales = ms.still_scales([run], max(horizon, int(round(10.0 * run.sample_rate_hz))))
        horizon = max(horizon, int(round(10.0 * run.sample_rate_hz)))   # position needs time to move
    scales = compute_zero_baseline_scales([run])
    still = float(np.sqrt(np.mean(residuals_for_run(params, run, vehicle, scales, True, None, horizon) ** 2)))
    c, err = _fit(run, params, vehicle, horizon, scales)
    n = run.n_samples
    halves = []
    if n >= 4 * horizon:
        for a, b in ((0, n // 2), (n // 2, n)):
            halves.append(_fit(_half(run, a, b), params, vehicle, horizon, scales, c0=c)[0])
    yaw = np.unwrap(Rotation.from_quat(run.orientation_quat).as_euler("xyz")[:, 2])
    turn = float(np.degrees(yaw.max() - yaw.min()))
    speed = float(np.linalg.norm(c[:2]))
    change = float(np.linalg.norm(halves[0] - halves[1])) if halves else None
    steady = None if change is None else change <= max(CHANGE_ABS_MPS, CHANGE_REL * float(np.linalg.norm(c)))
    return {"file": os.path.basename(path), "vx_mps": float(c[0]), "vy_mps": float(c[1]), "vz_mps": float(c[2]),
            "speed_mps": speed, "direction_deg": float(np.degrees(np.arctan2(c[1], c[0])) % 360.0),
            "first_half": None if not halves else [float(x) for x in halves[0]],
            "second_half": None if not halves else [float(x) for x in halves[1]],
            "half_difference_mps": change, "looks_constant": steady, "heading_range_deg": turn,
            "error_explained_pct": 100.0 * (1 - err / still) if still > 0 else 0.0,
            "error_still_water": still, "error_with_current": err, "samples": n}


def estimate_currents(files: list, params, vehicle, dataset_config, workers: int = 1) -> list:
    jobs = [(f, params.to_vector(), vehicle, dataset_config) for f in files]
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as ex:
            return list(ex.map(estimate_run, jobs))
    return [estimate_run(j) for j in jobs]


# ------------------------------------------------------------------ a current that changes with depth

_PROFILE = {}


def _profile_init(chunks, params, vehicle, horizon, scales):
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[var] = "1"
    _PROFILE.update(chunks=chunks, params=params, vehicle=vehicle, horizon=horizon, scales=scales)


def _profile_residuals(job):
    """One chunk's residuals, not divided by its length, so every reading counts the same whatever chunk it's in."""
    from objective import current_at_depth, residuals_for_run, run_with_current
    i, profile = job
    P = _PROFILE
    run, depth = P["chunks"][i]
    r = residuals_for_run(P["params"], run_with_current(run, current_at_depth(profile, depth)), P["vehicle"],
                          P["scales"], True, None, P["horizon"])
    return r * np.sqrt(run.n_samples)


def depth_nodes(depth: np.ndarray, spacing_m: float) -> np.ndarray:
    lo, hi = float(np.min(depth)), float(np.max(depth))
    n = max(1, int(round((hi - lo) / spacing_m)))
    return np.linspace(lo, hi, n + 1)


def estimate_profile(files: list, params, vehicle, dataset_config, spacing_m: float, workers: int = 1) -> dict:
    """One session's horizontal current at each depth node, from all its recordings together, by least squares on the
    model's 10 s predictions. {nodes, current (n, 2), se (n, 2), error_still_water, error_with_current, files}."""
    from scipy.optimize import least_squares
    from objective import compute_zero_baseline_scales, frame_depth, load_run, read_run_csv
    runs = [load_run(f, dataset_config) for f in files]
    depths = [frame_depth(read_run_csv(f), f) for f in files]
    horizon = max(2, int(round(10.0 * runs[0].sample_rate_hz)))
    if runs[0].channels is not None:
        import measurements as ms
        import state_smoother as sm
        sigma, _ = sm.choose_accel_sigma(runs, params, vehicle, dataset_config.sensor_noise)
        sm.set_anchors(runs, params, vehicle, sigma, dataset_config.sensor_noise)
        scales = ms.still_scales(runs, horizon)
        for r in runs:
            r.sensor_scales = scales
    chunk, chunks = 24 * horizon, []
    for r, d in zip(runs, depths):
        for a in range(0, r.n_samples, chunk):
            b = min(a + chunk, r.n_samples)
            if b - a >= 2 * horizon:
                piece = _half(r, a, b)
                piece.sensor_scales = r.sensor_scales
                chunks.append((piece, d[a:b]))
    if not chunks:
        raise ValueError("these recordings are too short to estimate a current from")
    nodes = depth_nodes(np.concatenate([d for _, d in chunks]), spacing_m)
    args = (chunks, params, vehicle, horizon, compute_zero_baseline_scales([c for c, _ in chunks]))
    pool = ProcessPoolExecutor(max_workers=workers, initializer=_profile_init, initargs=args) if workers > 1 else None
    if pool is None:
        _profile_init(*args)

    def profile(x):
        c = x.reshape(-1, 2)
        return np.column_stack([nodes, c, np.zeros(len(nodes))])

    def many(xs):
        jobs = [(i, profile(x)) for x in xs for i in range(len(chunks))]
        res = list(pool.map(_profile_residuals, jobs, chunksize=1)) if pool else [_profile_residuals(j) for j in jobs]
        n = len(chunks)
        lengths[:] = [len(p) for p in res[:n]]
        return [np.concatenate(res[k * n:(k + 1) * n]) for k in range(len(xs))]

    h, lengths = 1e-3, []

    def jac(x):
        out = many([x] + [x + h * e for e in np.eye(len(x))])
        return np.column_stack([(o - out[0]) / h for o in out[1:]])

    try:
        x0 = np.zeros(2 * len(nodes))
        r = least_squares(lambda x: many([x])[0], x0, jac=jac, bounds=(-3.0, 3.0), x_scale=0.1, xtol=1e-4, ftol=1e-5,
                          max_nfev=20)
        still = float(np.sqrt(np.mean(many([x0])[0] ** 2)))
        # standard errors by leaving out blocks of recording: neighbouring residuals aren't independent, so the usual
        # formula would be far too sure
        J, f = r.jac, r.fun
        sizes = lengths
        A = np.linalg.pinv(J.T @ J)
        edges = np.r_[0, np.cumsum(sizes)]
        S = sum(np.outer(g, g) for g in (J[a:b].T @ f[a:b] for a, b in zip(edges[:-1], edges[1:])))
        cov = A @ S @ A * (len(sizes) / max(1, len(sizes) - 1))
    finally:
        if pool is not None:
            pool.shutdown()
    return {"nodes": nodes, "current": r.x.reshape(-1, 2), "se": np.sqrt(np.diag(cov)).reshape(-1, 2),
            "error_still_water": still, "error_with_current": float(np.sqrt(np.mean(f ** 2))),
            "files": [os.path.basename(f) for f in files]}


def write_profiles(rows: list, out_csv: str, model_label: str) -> str:
    """currents.csv with a depth_m column, and current_estimates.md / .json beside it."""
    table = [{"file": f, "depth_m": z, "vx_mps": c[0], "vy_mps": c[1], "vz_mps": 0.0, "vx_se_mps": s[0], "vy_se_mps": s[1]}
             for r in rows for f in r["files"] for z, c, s in zip(r["nodes"], r["current"], r["se"])]
    pd.DataFrame(table).to_csv(out_csv, index=False, float_format="%.5f")
    folder = os.path.dirname(os.path.abspath(out_csv))
    L = ["# Estimated water currents, by depth\n",
         f"One current per depth for each session, estimated from how the vehicle moved under its logged thrust, with "
         f"{model_label}. Toward: degrees clockwise from north (the logs' world x axis). ± is one standard error.\n"]
    for r in rows:
        L += [f"\n## {', '.join(r['files'])}\n", "| Depth | North | East | Speed | Toward |", "|---|---|---|---|---|"]
        for z, c, s in zip(r["nodes"], r["current"], r["se"]):
            L.append(f"| {z:.0f} m | {100 * c[0]:+.1f} ± {100 * s[0]:.1f} cm/s | {100 * c[1]:+.1f} ± {100 * s[1]:.1f} cm/s | "
                     f"{100 * np.hypot(*c):.1f} cm/s | {np.degrees(np.arctan2(c[1], c[0])) % 360:.0f}° |")
        L.append(f"\nThe current explains {100 * (1 - r['error_with_current'] / r['error_still_water']):.0f}% of the model's "
                 f"still-water error.")
    L.append("\nLimit: the current changes with depth here, but not with time or place (see LIMITS.md).")
    md = os.path.join(folder, "current_estimates.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    with open(os.path.join(folder, "current_estimates.json"), "w", encoding="utf-8") as f:
        json.dump([{k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in r.items()} for r in rows], f, indent=2)
    return md


def verdict(r: dict) -> str:
    if r.get("unstable"):
        return ("no current estimated: with these parameters the simulation blew up on this recording, so it's held "
                "at still water. The parameters are unstable for its motion; check the calibration's limits")
    notes = []
    if r.get("model") == "default":
        notes.append("estimated with the uncalibrated default model, so rough: a drag error along the vehicle's "
                     "path looks just like a current (in tests, 20-60 cm/s off); estimate with a calibration "
                     "(--params), or use `strathe calibrate --estimate-current`, which alternates the two")
    if r["looks_constant"] is False:
        notes.append(f"the first and second halves disagree by {100 * r['half_difference_mps']:.0f} cm/s: the "
                     f"current changed during this recording, or the model can't separate it from drag; treat "
                     f"with care")
    elif r["looks_constant"] is None:
        notes.append("too short to check whether the current stayed constant")
    if r["heading_range_deg"] < MIN_TURN_DEG:
        notes.append(f"the vehicle only turned {r['heading_range_deg']:.0f} deg; a current along one heading is "
                     f"hard to tell from a drag error along it")
    return "; ".join(notes) if notes else "steady, and the vehicle turned enough to pin it down"


def write_outputs(rows: list, out_csv: str, model_label: str) -> str:
    df = pd.DataFrame([{k: r[k] for k in ("file", "vx_mps", "vy_mps", "vz_mps", "speed_mps", "direction_deg",
                                          "half_difference_mps", "looks_constant", "heading_range_deg",
                                          "error_explained_pct")} for r in rows])
    df.to_csv(out_csv, index=False, float_format="%.4f")
    md = os.path.join(os.path.dirname(os.path.abspath(out_csv)), "current_estimates.md")
    L = ["# Estimated water currents\n",
         f"One constant current per recording, estimated from how the vehicle moved under its logged thrust, "
         f"with {model_label}. Directions are where the water flows toward, degrees clockwise from north (the "
         f"logs' world x axis). Calibration reads `{os.path.basename(out_csv)}` automatically when it's in the logs "
         f"folder.\n", "| Recording | Current | Toward | Error explained | Check |", "|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['file']} | {100 * r['speed_mps']:.0f} cm/s (vertical {100 * r['vz_mps']:+.0f}) | "
                 f"{r['direction_deg']:.0f}° | {r['error_explained_pct']:.0f}% | {verdict(r)} |")
    flagged = sum(1 for r in rows if r["looks_constant"] is False)
    unstable = [r["file"] for r in rows if r.get("unstable")]
    if rows and rows[0].get("model") == "default":
        L.append("\n**Rough estimates:** made with the uncalibrated default model. Use them only as a starting "
                 "point; `strathe calibrate --estimate-current` refines them with a calibration.")
    L.append("")
    L.append(f"**{flagged} of {len(rows)} recording(s)** look like the current changed during them."
             if flagged else "Every recording's current looks constant over the recording.")
    if unstable:
        L.append(f"\n**No current for {len(unstable)} recording(s)** ({', '.join(unstable)}): the simulation blew up "
                 f"on them with these parameters, so they're held at still water.")
    L.append("\nLimit: this estimates one constant current per recording. A current that changes within a "
             "recording, or varies from place to place, isn't modelled (see LIMITS.md).")
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    with open(os.path.join(os.path.dirname(os.path.abspath(out_csv)), "current_estimates.json"), "w",
              encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    return md


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True, help="logs in Strathe's CSV layout")
    ap.add_argument("--params", help="calibrated_parameters.yaml to use as the vehicle model "
                                     "(default: the vehicle description's defaults, rougher)")
    ap.add_argument("--spec", default="vehicle_spec.yaml")
    ap.add_argument("--sampling-rate-hz", type=float, help="default: ingest_report.json, else 10")
    ap.add_argument("--torque-reference-offset-m", type=float, nargs=3,
                    help="default: ingest_report.json, else vehicle_spec.yaml")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", help="default: <data-dir>/currents.csv")
    ap.add_argument("--sensors", nargs="+", default=["auto"], help="as run_calibration.py --sensors (#96)")
    ap.add_argument("--by-depth", type=float, metavar="M", help="a current that changes with depth: one every M metres, "
                                                                "shared by a session's recordings")
    args = ap.parse_args(argv)
    if args.by_depth is not None and not args.by_depth > 0:
        ap.error("--by-depth: metres between depths, a positive number")
    from build_two_agent_cores import load_calibrated_parameters
    from data_split import discover_csv_files
    from objective import DatasetConfig
    from optimizer import initial_parameters, load_vehicle_spec
    from run_calibration import spec_torque_reference_offset
    info = {}
    ip = os.path.join(args.data_dir, "ingest_report.json")
    if os.path.exists(ip):
        with open(ip, encoding="utf-8") as f:
            info = json.load(f)
    spec = load_vehicle_spec(args.spec)
    rate = args.sampling_rate_hz or info.get("sampling_rate_hz") or 10.0
    offset = args.torque_reference_offset_m or info.get("torque_reference_offset_m") or \
        spec_torque_reference_offset(spec)
    files, _ = discover_csv_files(args.data_dir)
    if not files:
        print(f"ERROR: no logs in {args.data_dir}", file=sys.stderr)
        return 2
    params = load_calibrated_parameters(args.params) if args.params else initial_parameters(spec)
    label = (f"the calibration `{os.path.basename(os.path.dirname(os.path.abspath(args.params)))}`" if args.params
             else "the vehicle description's default (uncalibrated) values")
    import measurements as ms
    from run_calibration import _sensor_mounts
    noise, _ = ms.smoother_noise(args.data_dir, ms.sensor_mounts(spec.raw), [])   # as calibrate's smoother has it
    late = {k: v[0] for k, v in ms.given_delays(args.data_dir, ms.sensor_mounts(spec.raw)).items()}
    mp = os.path.join(os.path.dirname(os.path.abspath(args.params)), "metrics.json") if args.params else ""
    if os.path.exists(mp):   # the delay the calibration took off a late sensor's fixes
        with open(mp, encoding="utf-8") as f:
            late = {k: d["applied_s"] for k, d in ((json.load(f).get("sensor_suite") or {}).get("fix_delays")
                                                    or {}).items() if "applied_s" in d}
    dc = DatasetConfig(float(rate), tuple(offset), None, sensors=tuple(args.sensors), lever_arms=_sensor_mounts(spec),
                       sensor_noise=noise, fix_delays=tuple((k, v) for k, v in sorted(late.items()) if v) or None,
                       actuators=spec.vehicle.actuators, thruster_dynamics=spec.vehicle.thruster_dynamics)
    print(f"Estimating the current in {len(files)} recording(s) at {rate:g} Hz with {label}...", flush=True)
    if args.by_depth:
        from data_split import extract_date
        sessions = {}
        for f in files:
            try:
                key = extract_date(f)
            except ValueError:
                key = os.path.basename(f)
            sessions.setdefault(key, []).append(f)
        rows = [estimate_profile(fs, params, spec.vehicle, dc, args.by_depth, args.workers) for fs in sessions.values()]
        out = args.out or os.path.join(args.data_dir, "currents.csv")
        md = write_profiles(rows, out, label)
        for r in rows:
            for z, c, s in zip(r["nodes"], r["current"], r["se"]):
                print(f"  {r['files'][0]:<32} {z:5.0f} m  north {100 * c[0]:+6.1f} ± {100 * s[0]:.1f}  east "
                      f"{100 * c[1]:+6.1f} ± {100 * s[1]:.1f} cm/s")
        print(f"Wrote {out} and {md}")
        return 0
    rows = estimate_currents(files, params, spec.vehicle, dc, args.workers)
    for r in rows:
        r["model"] = "calibration" if args.params else "default"
    out = args.out or os.path.join(args.data_dir, "currents.csv")
    md = write_outputs(rows, out, label)
    for r in rows:
        if r.get("unstable"):
            print(f"  {r['file']:<40} {verdict(r)}")
            continue
        print(f"  {r['file']:<40} {100 * r['speed_mps']:5.1f} cm/s toward {r['direction_deg']:5.0f} deg  "
              f"({r['error_explained_pct']:.0f}% of the error explained) - {verdict(r)}")
    print(f"Wrote {out} and {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
