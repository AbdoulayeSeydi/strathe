"""
#100's known truth with every parameter inside its limits (Part 0 found synthetic_96's truth, an old calibration,
has 14 of its 22 free parameters at their limits, so a proof on it says nothing about them).

interior_truth(seed): the reference description's own starting values (vehicle_spec.yaml), each changed by a
seed-fixed random amount: x (1 + U(-0.2, 0.2)) for a value away from zero, + U(-0.1, 0.1) x its range for one at
zero, then kept between 3% and 97% of its range. Fixed parameters keep the description's values; the thruster lag
stays 0 (the logged wrench is the applied one). The mass matrix is checked positive definite. Written as a
calibrated_parameters.yaml-shaped file that synthetic_96.truth_dataset(truth_path=...) reads.
"""
from __future__ import annotations

import os

import numpy as np
import yaml

from synthetic_96 import SPEC_BLUEROV2

EDGE = 0.03


def interior_truth(seed: int, spec_path: str = SPEC_BLUEROV2):
    from dataclasses import replace
    from dynamics_model import CalibrationParameters, mass_matrix
    from optimizer import initial_parameters, load_vehicle_spec, parameter_bounds
    spec = load_vehicle_spec(spec_path)
    p = replace(initial_parameters(spec), thruster_time_constant_s=0.0)
    x = p.to_vector()
    lb, ub = parameter_bounds(spec)
    rng = np.random.default_rng([99, seed])   # 99: the stream it was tuned with (m0/tune), kept as the item became #100
    free = ub > lb
    width = np.where(free, ub - lb, 1.0)
    for i in np.flatnonzero(free):
        if p.param_names[i] == "thruster_time_constant_s":
            continue
        if abs(x[i]) > 1e-9:
            x[i] *= 1 + rng.uniform(-0.2, 0.2)
        else:
            x[i] += rng.uniform(-0.1, 0.1) * width[i]
        x[i] = float(np.clip(x[i], lb[i] + EDGE * width[i], ub[i] - EDGE * width[i]))
    truth = CalibrationParameters.from_vector(x)
    truth.validate()
    mass_matrix(truth, spec.vehicle)   # raises if the changed values made a non-physical mass matrix
    return truth


def write_truth(seed: int, folder: str, spec_path: str = SPEC_BLUEROV2) -> str:
    truth = interior_truth(seed, spec_path)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"truth_100_seed{seed}.yaml")
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump({"parameters": {n: float(v) for n, v in zip(truth.param_names, truth.to_vector())},
                        "note": f"#100 interior known truth, seed {seed} (stress/synthetic_100.py)"}, f, sort_keys=False)
    return path
