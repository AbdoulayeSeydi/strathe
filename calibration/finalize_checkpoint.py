#!/usr/bin/env python3
"""
finalize_checkpoint.py -- turn an interrupted or stopped calibration into a
usable result: the best parameters in its checkpoint.yaml, evaluated on the
training and held-out runs, written in the same layout run_calibration.py
writes (calibrated_parameters.yaml + metrics.json), so calibration_report.py
and everything else can use it.

    python finalize_checkpoint.py --checkpoint ../calibration_output_x/checkpoint.yaml \
        --data-dir <logs> --heldout-dates 16-02-2024 19-02-2024 \
        [--axis-scaling zero_rms] [--exclude-axes p q] [--reason "stopped at a plateau"]

The result is always marked as NOT converged (metrics.json optimizer.converged
= false, with the reason and the evaluation count), and the report says so.
Pass the same objective options the run used; they are recorded, not re-run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import yaml

from checkpoint_io import CheckpointError, read_checkpoint
from data_split import discover_csv_files, split_by_date
from dynamics_model import CalibrationParameters
from objective import read_currents_file
from objective import (DatasetConfig, load_run, mean_run_rmse, mean_run_rmse_where_stable, rmse_by_dof_where_stable,
                       skill_vs_zero, zero_baseline_rmse)
from optimizer import initial_parameters, load_vehicle_spec
from run_calibration import (SKILL_EVAL_HORIZON_S, _get_git_commit, _jsonable, excluded_axis_setup, free_decay_setup,
                             spec_torque_reference_offset)


def _per_dof(params, runs, vehicle, horizon=None):
    from run_calibration import _average_rmse_by_dof
    return _average_rmse_by_dof(params, runs, vehicle, horizon)


def _sensor_setup(train, held, params, default, spec, data_dir, sampling_rate_hz, horizon_samples, sensors,
                  use_accelerometer, accel_sigma, unseen="infer", checkpoint=None) -> tuple:
    """The sensor suite (#96), as the fit had it: the same windows, axes held, smoother noise and scales; each
    window's start from the smoother with the checkpoint's values. Returns (info, horizon_samples, held params)."""
    import types
    import state_smoother as sm
    from optimizer import CalibrationConfig
    from run_calibration import apply_noted_delays, sensor_fit_summary, sensor_suite_setup, smoother_noise_of
    cc = CalibrationConfig(horizon_samples=horizon_samples)
    cfg = types.SimpleNamespace(calibration_config=cc, sampling_rate_hz=sampling_rate_hz, data_dir=data_dir,
                                smoother_accel_sigma=accel_sigma, sensors=tuple(sensors),
                                use_accelerometer=use_accelerometer, unseen=unseen)
    info = sensor_suite_setup(cfg, train, held, default, spec.vehicle, spec)
    if checkpoint:   # the delays the checkpoint's own round took off (#98), not this fresh scan's
        apply_noted_delays(checkpoint, train, held, info["fix_delays"])
    sm.set_anchors(train + held, params, spec.vehicle, info["smoother"]["accel_sigma_mps2"],
                   smoother_noise_of(info))
    info["fit"] = sensor_fit_summary(default, params, train, held, spec.vehicle)
    return info, cc.horizon_samples, cc.fixed_params or {}


def finalize(checkpoint: str, data_dir: str, spec_path: str, heldout_dates, out_dir: str, sampling_rate_hz: float,
             torque_offset=None, axis_scaling: str = "none", exclude_axes=(), horizon_samples=None,
             reason: str = "", current_world=None, current_by_file=None, free_decay=None, sensors=("auto",),
             use_accelerometer: bool = False, accel_sigma=None, unseen: str = "infer") -> dict:
    ck = read_checkpoint(checkpoint)
    params = CalibrationParameters(**ck["best_parameters_so_far"])
    spec = load_vehicle_spec(spec_path)
    offset = tuple(torque_offset) if torque_offset is not None else spec_torque_reference_offset(spec)
    if current_world is None:
        from current import current_from_spec
        current_world = current_from_spec(spec)
    current_world = None if current_world is None or not np.any(current_world) else tuple(map(float, current_world))
    from run_calibration import _sensor_mounts
    dc = DatasetConfig(sampling_rate_hz, offset, current_world, current_by_file, sensors=tuple(sensors),
                       use_accelerometer=use_accelerometer, lever_arms=_sensor_mounts(spec),
                       actuators=spec.vehicle.actuators, thruster_dynamics=spec.vehicle.thruster_dynamics)
    split = split_by_date(discover_csv_files(data_dir)[0], heldout_dates=heldout_dates)
    train = [load_run(f, dc) for f in split.train_files]
    held = [load_run(f, dc) for f in split.heldout_files]
    if len({r.channels is not None for r in train + held}) > 1:   # as run_calibration does: one objective for all
        from dataclasses import replace as _replace
        dc = _replace(dc, sensors=("all",))
        train = [load_run(f, dc) for f in split.train_files]
        held = [load_run(f, dc) for f in split.heldout_files]
    default = initial_parameters(spec)
    v = spec.vehicle
    fin_info = None
    if spec.vehicle.actuators is not None and spec.vehicle.actuators.fins:   # as the fit had it (fin_fit.py, #97)
        import fin_fit
        fin_info = fin_fit.setup(train, spec.vehicle.actuators, default, None)
        if horizon_samples is None and train and train[0].channels is None:
            horizon_samples = fin_fit.window_samples(train)
    sensor_info, sensor_held = None, {}
    if train and train[0].channels is not None:
        sensor_info, horizon_samples, sensor_held = _sensor_setup(train, held, params, default, spec, data_dir,
                                                                  sampling_rate_hz, horizon_samples, sensors,
                                                                  use_accelerometer, accel_sigma, unseen, checkpoint)
    # a blow-up is reported, not a crash; what an error is read against covers the recordings it survived (as
    # run_calibration does)
    cal_held, ok_held = rmse_by_dof_where_stable(params, held, v)
    zero = zero_baseline_rmse(ok_held or held)
    short = max(2, int(round(SKILL_EVAL_HORIZON_S * sampling_rate_hz)))
    cal_short, ok_short = rmse_by_dof_where_stable(params, held, v, short)
    zero_short = zero_baseline_rmse(ok_short or held)
    diverged_full, diverged_short = len(held) - len(ok_held), len(held) - len(ok_short)
    n_evals = None
    timing = os.path.join(os.path.dirname(checkpoint), "eval_timing.csv")
    if os.path.exists(timing):
        with open(timing, encoding="utf-8") as f:
            n_evals = sum(1 for _ in f) - 1
    from optimizer import held_by_bounds, parameter_bounds
    held_params = held_by_bounds(*parameter_bounds(spec), list(default.param_names)) or None
    if exclude_axes:
        held_params = {**(held_params or {}), **excluded_axis_setup(exclude_axes, None, default)[1]}
    free_decay_info = free_decay_setup(free_decay, spec, default) if free_decay else None
    if free_decay_info:  # the fit held these, so the checkpoint has them already; recorded for the report
        held_params = {**(held_params or {}), **free_decay_info["held"]}
    if sensor_held:   # axes no sensor sees: held by the fit, recorded for the report (#96)
        held_params = {**(held_params or {}), **sensor_held}
    cal_train, ok_train = rmse_by_dof_where_stable(params, train, v)
    mean_train, mean_ok_train = mean_run_rmse_where_stable(params, train, v)
    mean_held, mean_ok_held = mean_run_rmse_where_stable(params, held, v)
    rmse = {"default_train": mean_run_rmse(default, mean_ok_train or train, v),
            "default_heldout": mean_run_rmse(default, mean_ok_held or held, v),
            "calibrated_train": mean_train, "calibrated_heldout": mean_held}
    metrics = {
        "dataset": {"train_dates": split.train_groups, "heldout_dates": split.heldout_groups,
                    "n_train_files": len(train), "n_heldout_files": len(held),
                    **({"split_mode": split.mode, "split_warning": split.warning}   # one session (#93)
                       if split.mode != "dates" else {})},
        "optimizer": {"converged": False, "cost": ck.get("best_cost_so_far"), "nfev": n_evals,
                      "message": f"finalized from checkpoint, not formally converged: {reason or 'run stopped'}",
                      "restart_costs": ck.get("restart_costs"),
                      **({"auto_restart": ck["auto_restart"]} if ck.get("auto_restart") else {})},  # retried (#93)
        "rmse": rmse,
        "per_dof": {"default_train": _per_dof(default, ok_train or train, v).tolist(),
                    "default_heldout": _per_dof(default, ok_held or held, v).tolist(),
                    "calibrated_train": cal_train.tolist(),
                    "calibrated_heldout": cal_held.tolist()},
        "skill_vs_zero": {"zero_heldout": zero.tolist(),
                          "calibrated_heldout_full_replay": skill_vs_zero(cal_held, zero).tolist(),
                          "calibrated_heldout_short_windows": skill_vs_zero(cal_short, zero_short).tolist(),
                          **({"zero_heldout_short_windows": zero_short.tolist()} if diverged_full or diverged_short
                             else {}),
                          "short_window_s": SKILL_EVAL_HORIZON_S,
                          "diverged_heldout": {"full_replay": diverged_full, "short_windows": diverged_short,
                                               "runs": len(held)},
                          "meaning": "1 - RMSE/RMSE_zero per axis [u,v,w,p,q,r]; <= 0 = no better than "
                                     "predicting no motion"},
        "objective": {"axis_scaling": axis_scaling, "prediction_horizon_samples": horizon_samples,
                      "excluded_axes": list(exclude_axes), "torque_reference_offset_m": list(offset),
                      "current_world_mps": None if current_world is None else list(current_world),
                      "held_parameters": held_params, "free_decay": free_decay_info,
                      "sampling_rate_hz": sampling_rate_hz,
                      "current_by_file": None if not current_by_file else [[f, list(c)] for f, c in current_by_file]},
        "reproducibility": {"git_commit": _get_git_commit(), "spec_path": spec_path, "data_dir": data_dir,
                            "checkpoint": os.path.abspath(checkpoint),
                            "timestamp_utc": datetime.now(timezone.utc).isoformat()},
        "success": False,
    }
    from run_calibration import ATTITUDE_STAGE_FILE, FIN_STAGE_FILE, read_stage
    # a second stage that started, so this checkpoint is that stage's: a fin vehicle's flights, or `--attitude flights`
    stage = read_stage(checkpoint, FIN_STAGE_FILE if fin_info is not None else ATTITUDE_STAGE_FILE)
    if fin_info is not None:
        if stage:
            fin_info.update(stage, plain=fin_info["plain"] + stage["plain"])
        metrics["fins"] = _jsonable(fin_info)
    elif stage:
        metrics["attitude_flights"] = stage
    if stage:
        metrics["objective"]["attitude"] = "flights"
    elif fin_info is None:   # (a fin fit made before its stage file existed doesn't say which stage this is)
        metrics["objective"]["attitude"] = "logged"
    if sensor_info is not None:
        metrics["sensor_suite"] = _jsonable(sensor_info)
        metrics["objective"]["sensors"] = sensor_info["sensors_asked"]
        metrics["objective"]["use_accelerometer"] = sensor_info["use_accelerometer"]
        metrics["skill_vs_zero"]["meaning"] += "; u, v, w are NaN where no DVL read: see sensor_suite.fit"
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "calibrated_parameters.yaml"), "w", encoding="utf-8") as f:
        yaml.dump({"generated_at_utc": metrics["reproducibility"]["timestamp_utc"],
                   "spec_version": spec.raw.get("schema_version", "unknown"),
                   "git_commit": metrics["reproducibility"]["git_commit"],
                   "vehicle_mass_kg": float(spec.vehicle.mass_kg),
                   **({"vehicle_restoring": spec.vehicle.restoring} if spec.vehicle.restoring != "simplified" else {}),
                   **({"vehicle_attitude_hold": spec.vehicle.attitude_hold} if spec.vehicle.attitude_hold != "sample" else {}),
                   "note": metrics["optimizer"]["message"] + (f" ({n_evals} evaluations)" if n_evals else ""),
                   "parameters": {n: float(getattr(params, n)) for n in params.param_names},
                   **({"sensors": {"channels": sensor_info["channels"],
                                   "held_unobserved": sensor_info["held_unobserved"]}} if sensor_info else {})},
                  f, sort_keys=False)
    with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    return metrics


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--spec", default="vehicle_spec.yaml")
    ap.add_argument("--heldout-dates", "--heldout-recordings", dest="heldout_dates", nargs="+", default=None,
                    help="default: the latest 30%% of recording dates (at least one), as run_calibration.py does")
    ap.add_argument("--output-dir", help="default: the checkpoint's folder")
    ap.add_argument("--sampling-rate-hz", type=float, default=10.0)
    ap.add_argument("--torque-reference-offset-m", type=float, nargs=3, default=None)
    ap.add_argument("--axis-scaling", choices=["none", "zero_rms"], default="none")
    ap.add_argument("--exclude-axes", nargs="+", choices=["p", "q"], default=[])
    ap.add_argument("--prediction-horizon-samples", type=int, default=None)
    ap.add_argument("--prediction-horizon-s", type=float, default=None, help="the same, in seconds (as the fit's)")
    ap.add_argument("--current-world-mps", type=float, nargs=3, default=None)
    ap.add_argument("--currents-file", default=None, help="currents.csv: a current per recording")
    ap.add_argument("--free-decay", default=None, help="the free_decay.yaml the fit held (run_calibration.py)")
    ap.add_argument("--reason", default="")
    ap.add_argument("--sensors", nargs="+", default=["auto"], help="as run_calibration.py --sensors (#96)")
    ap.add_argument("--use-accelerometer", action="store_true")
    ap.add_argument("--unseen", choices=("infer", "hold"), default="infer", help="as run_calibration.py --unseen (#96)")
    ap.add_argument("--smoother-accel-sigma", type=float, default=None)
    ap.add_argument("--anchor-rounds", type=int, default=None, help=argparse.SUPPRESS)  # accepted, not used here
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    out = args.output_dir or os.path.dirname(os.path.abspath(args.checkpoint))
    if args.prediction_horizon_samples is None and args.prediction_horizon_s is not None:
        args.prediction_horizon_samples = max(2, int(round(args.prediction_horizon_s * args.sampling_rate_hz)))
    try:
        m = finalize(args.checkpoint, args.data_dir, args.spec, args.heldout_dates, out, args.sampling_rate_hz,
                     args.torque_reference_offset_m, args.axis_scaling, tuple(args.exclude_axes),
                     args.prediction_horizon_samples, args.reason, args.current_world_mps,
                     None if not args.currents_file else read_currents_file(args.currents_file), args.free_decay,
                     tuple(args.sensors), args.use_accelerometer, args.smoother_accel_sigma, args.unseen)
    except CheckpointError as e:
        print(f"❌ {e}")
        return 2
    sk = m["skill_vs_zero"]["calibrated_heldout_full_replay"]
    print(f"Wrote {out}/calibrated_parameters.yaml and metrics.json (NOT converged: {m['optimizer']['message']})")
    print("Held-out skill vs predicting no motion [u v w p q r]: " + " ".join(f"{x:+.2f}" for x in sk))
    if m.get("sensor_suite"):
        fit = m["sensor_suite"]["fit"]["skill_heldout"]
        print("Held-out skill per sensor axis: " + ", ".join(f"{k} {'n/a' if x is None else f'{x:+.2f}'}"
                                                             for k, x in fit.items()))
    dv = m["skill_vs_zero"]["diverged_heldout"]
    if dv["full_replay"] or dv["short_windows"]:
        print(f"⚠️  With these values the simulation diverges on {dv['full_replay']} of {dv['runs']} held-out "
              f"recordings (whole-run replay) and {dv['short_windows']} ({SKILL_EVAL_HORIZON_S:g} s windows); the "
              f"skill above is over the rest. Don't simulate with this calibration.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
