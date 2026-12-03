"""A slow fin vehicle's flights scored as the fit came (validation.fin_flights under fin_fit.MIN_SPEED_MPS), on held-out
recordings no fit or check has seen (triage, 2 Dec: T-prestero-slow). Bars committed before any row ran.

Why: on Prestero's REMUS at 0.26 m/s, with no current and no change of trim, validation's re-trim invented fin trims of 4-8
degrees and its sideways flow read the vehicle's own sideslip as a current: TS-slow-linear's fit scored 6.0 degrees of 30 s
heading, 2.83 as it came. Disclosure: the 0.3 m/s gate is fin_fit's own floor for fin authority, applied here after that
result was seen; these rows' recordings are new.

Rows: the fits of stress/run_tslow.py (TS-slow-linear, TS-slow-sample; trained on data seed 12), unchanged, scored on the
held-out day of new recordings of the same vehicle and plan (Prestero's REMUS, rich, 1000 rpm, 600 s held out), data
seeds 13 and 14:
  TV-linear-s13  TV-linear-s14  TV-sample-s13  TV-sample-s14   validation as it is now (the gate)
  each with -main beside it: the same fit and recordings flown as main flies them (re-trim and sideways flow), recorded
  for comparison, judged by the same bars
Pre-registered bars: #97's own flight bars (run_97.FLY and TURN_OF_HOLD, judge_flight), unchanged. Reading, fixed now: the
gate is right if both TV-linear rows pass and the -main rows score worse.
Run from calibration/: python3 stress/run_tval.py"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from dataclasses import replace

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from common import record  # noqa: E402

F = "tval"
WORK = os.path.expanduser("~/strathe_triage/r_tval")
FITS = os.path.expanduser("~/strathe_triage/r_tslow")
SEEDS = (13, 14)
HOLDS = {"linear": "TS-slow-linear", "sample": "TS-slow-sample"}


def _bars() -> dict:
    import run_97 as R
    return {"fly": R.FLY, "turn_of_hold": R.TURN_OF_HOLD, "seeds": SEEDS, "rpm": 1000.0, "fits": HOLDS}


def bars_hash() -> str:
    return hashlib.sha256(json.dumps(_bars(), sort_keys=True).encode()).hexdigest()[:12]


def _heldout(seed: int, spec, metrics) -> list:
    import fin_truth as T
    from data_split import discover_csv_files, split_by_date
    from objective import load_run
    from run_calibration import _sensor_mounts
    from validation import dataset_config_from_metrics
    d = os.path.join(WORK, f"data-s{seed}")
    if not os.path.isdir(d):
        T.write_set("prestero", d, "rich", train_s=900.0, rate=10.0, seed=seed, rpm=1000.0)
    dc = replace(dataset_config_from_metrics(metrics, 10.0, spec.vehicle.actuators, spec.vehicle.thruster_dynamics),
                 lever_arms=_sensor_mounts(spec))
    split = split_by_date(discover_csv_files(d)[0], heldout_dates=metrics["dataset"]["heldout_dates"])
    return [load_run(f, dc) for f in split.heldout_files]


def _main_way(params, models, runs, vehicle) -> dict:
    """validation's fin flights as main flies them: re-trim and sideways flow at any speed."""
    import validation as val
    flown, _ = val.with_sideways_offsets(runs)
    trimmed, notes = val.retrim_by_deployment(params, vehicle, flown)
    per = {"calibrated": trimmed} if any(v["retrimmed"] for v in notes.values()) else None
    return {"fin_free_run": val.fin_free_run(models, runs, vehicle, run_params=per, flow=True)}


def main() -> int:
    import run_97 as R
    import validation as val
    from dynamics_model import CalibrationParameters
    from optimizer import initial_parameters, load_vehicle_spec
    ok_all = True
    for hold, fit in HOLDS.items():
        f = os.path.join(FITS, fit)
        params = CalibrationParameters(**yaml.safe_load(open(f + "/fit/calibrated_parameters.yaml"))["parameters"])
        metrics = json.load(open(f + "/fit/metrics.json"))
        spec = load_vehicle_spec(f + "/spec.yaml")
        models = {"calibrated": params, "default": initial_parameters(spec)}
        for seed in SEEDS:
            t0 = time.time()
            runs = _heldout(seed, spec, metrics)
            for way, v in (("", val.fin_flights(params, models, runs, spec.vehicle)),
                           ("-main", _main_way(params, models, runs, spec.vehicle))):
                ok, n = R.judge_flight(v)
                n.update(bars=bars_hash(), slow=v.get("fin_slow"), hold=hold, seed=seed)
                row = f"TV-{hold}-s{seed}{way}"
                exp = (f"30 s median heading <= {R.FLY['heading_deg']}, pitch <= {R.FLY['pitch_deg']}, depth <= "
                       f"{R.FLY['depth_m']}; turn rate <= {R.TURN_OF_HOLD} of holding")
                record(F, row, "validation", hold, ("as validation flies it now" if not way else "as main flew it") +
                       f": {fit}'s fit on new held-out recordings (seed {seed})", "Prestero's REMUS, 0.26 m/s", n, exp,
                       ok, time.time() - t0)
                if not way:
                    ok_all &= ok if hold == "linear" else True
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
