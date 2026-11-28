"""A propeller's reaction torque in roll (CalibrationParameters.thrust_roll_arm, triage 28 Nov): roll moment per newton
of logged surge force. 0 (the default, every model before it) changes nothing; set, both physics paths add it alike."""
from dataclasses import replace

import numpy as np
import pytest
import yaml

from dynamics_model import CalibrationParameters, SimulationConfig, TrajectoryInputs, compute_acceleration, simulate_trajectory
from fast_dynamics import FastDynamics
from optimizer import initial_parameters, load_vehicle_spec, parameter_bounds

SPEC = "vehicle_spec.yaml"


def test_held_at_zero_unless_the_description_lists_it(tmp_path):
    spec = load_vehicle_spec(SPEC)
    p = initial_parameters(spec)
    i = p.param_names.index("thrust_roll_arm")
    lb, ub = parameter_bounds(spec)
    assert p.thrust_roll_arm == 0.0 and lb[i] == ub[i] == 0.0
    raw = yaml.safe_load(open(SPEC))
    raw["calibration_targets"]["propeller_torque"] = {"thrust_roll_arm": {
        "unit": "m", "initial_guess": 0.0, "bounds": [-0.05, 0.05], "bounds_rationale": "test", "source": "test", "confidence": "assumed"}}
    path = tmp_path / "s.yaml"
    path.write_text(yaml.safe_dump(raw))
    lb, ub = parameter_bounds(load_vehicle_spec(str(path)))
    assert (lb[i], ub[i]) == (-0.05, 0.05)


def test_an_older_calibration_file_loads_with_it_at_zero():
    p = initial_parameters(load_vehicle_spec(SPEC))
    old = {n: float(getattr(p, n)) for n in p.param_names if n != "thrust_roll_arm"}
    assert CalibrationParameters(**old).thrust_roll_arm == 0.0


def test_it_adds_roll_moment_per_newton_of_surge_in_both_paths():
    spec = load_vehicle_spec(SPEC)
    p0 = initial_parameters(spec)
    p = replace(p0, thrust_roll_arm=0.02)
    v, tau = np.array([0.4, 0.05, 0.0, 0.1, 0.0, 0.0]), np.array([30.0, 0.0, 5.0, 0.0, 0.0, 0.0])
    ref = compute_acceleration(p, spec.vehicle, v, tau, 0.05, -0.02)[0]
    shifted = compute_acceleration(p0, spec.vehicle, v, tau + np.array([0, 0, 0, 0.02 * 30.0, 0, 0]), 0.05, -0.02)[0]
    assert np.allclose(ref, shifted, atol=1e-12)                       # exactly a roll torque of arm x Fx
    fast = FastDynamics(p, spec.vehicle).acceleration(list(v), list(tau), 0.05, -0.02)
    assert np.allclose(fast, ref, atol=1e-10)
    assert not np.allclose(ref, compute_acceleration(p0, spec.vehicle, v, tau, 0.05, -0.02)[0])


def test_zero_is_the_model_before_it_bit_for_bit():
    spec = load_vehicle_spec(SPEC)
    p = initial_parameters(spec)
    rng = np.random.default_rng(1)
    tr = TrajectoryInputs(nu0=np.zeros(6), forces_torques=rng.normal(0, 10, (60, 6)), roll_pitch_series=rng.normal(0, .1, (60, 2)))
    a = simulate_trajectory(p, spec.vehicle, SimulationConfig(dt=.1), tr).nu
    b = simulate_trajectory(replace(p, thrust_roll_arm=0.0), spec.vehicle, SimulationConfig(dt=.1), tr).nu
    assert np.array_equal(a, b)
