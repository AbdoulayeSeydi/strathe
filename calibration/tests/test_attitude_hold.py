"""The teacher-forced replay's attitude hold (dynamics_model.VehicleConstants.attitude_hold, triage 28 Nov).

"sample" (the default) is today's replay, bit for bit. "linear" interpolates the logged roll and pitch within each step:
on a fin vehicle's own flight, that makes the truth the replay's own answer, where the sample hold doesn't."""
from dataclasses import replace

import numpy as np
import pytest
import yaml

from dynamics_model import SimulationConfig, TrajectoryInputs, simulate_trajectory
from optimizer import initial_parameters, load_vehicle_spec

SPEC = "vehicle_spec.yaml"


def _trajectory(n=120, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(n) * 0.1
    rp = np.c_[0.3 * np.sin(0.9 * t), 0.25 * np.cos(0.7 * t + 0.4)]   # attitude that moves within each 0.1 s step
    F = rng.normal(0, 8, (n, 6))
    return TrajectoryInputs(nu0=np.array([0.3, 0, 0, 0, 0, 0.0]), forces_torques=F, roll_pitch_series=rp)


def test_the_default_is_the_sample_hold_bit_for_bit():
    spec = load_vehicle_spec(SPEC)
    assert spec.vehicle.attitude_hold == "sample"
    p, tr = initial_parameters(spec), _trajectory()
    a = simulate_trajectory(p, spec.vehicle, SimulationConfig(dt=0.1), tr).nu
    b = simulate_trajectory(p, replace(spec.vehicle, attitude_hold="sample"), SimulationConfig(dt=0.1), tr).nu
    assert np.array_equal(a, b)


def test_linear_differs_and_the_fast_path_matches_the_reference_loop():
    spec = load_vehicle_spec(SPEC)
    p, tr = initial_parameters(spec), _trajectory()
    lin = replace(spec.vehicle, attitude_hold="linear")
    fast = simulate_trajectory(p, lin, SimulationConfig(dt=0.1), tr).nu
    ref = simulate_trajectory(p, lin, SimulationConfig(dt=0.1, debug=True), tr).nu   # the reference loop
    assert np.allclose(fast, ref, atol=1e-9)
    held = simulate_trajectory(p, spec.vehicle, SimulationConfig(dt=0.1), tr).nu
    assert np.abs(fast - held).max() > 1e-4      # the attitude between samples matters


def test_constant_attitude_gives_the_same_answer_either_way():
    spec = load_vehicle_spec(SPEC)
    p, tr = initial_parameters(spec), _trajectory()
    tr = replace(tr, roll_pitch_series=np.tile([0.2, -0.1], (tr.forces_torques.shape[0], 1)))
    a = simulate_trajectory(p, spec.vehicle, SimulationConfig(dt=0.1), tr).nu
    b = simulate_trajectory(p, replace(spec.vehicle, attitude_hold="linear"), SimulationConfig(dt=0.1), tr).nu
    assert np.allclose(a, b, atol=1e-12)


def test_the_description_sets_it_and_a_bad_value_is_refused(tmp_path):
    raw = yaml.safe_load(open(SPEC))
    for value, ok in (("linear", True), ("sample", True), ("cubic", False)):
        raw["attitude_hold"] = value
        path = tmp_path / f"{value}.yaml"
        path.write_text(yaml.safe_dump(raw))
        if ok:
            assert load_vehicle_spec(str(path)).vehicle.attitude_hold == value
        else:
            with pytest.raises(ValueError, match="attitude_hold"):
                load_vehicle_spec(str(path))


def test_on_a_fin_vehicles_own_flight_linear_makes_the_truth_the_answer():
    """The #97 recovery rows' truth: a fin vehicle flying itself (validation.free_run integrates its attitude every
    sub-step), replayed in 5 s windows on its logged attitude with the true values. With the sample hold the truth
    doesn't reproduce its own flight; with the linear hold it does, to a small fraction of that."""
    import os
    import pandas as pd
    from scipy.spatial.transform import Rotation
    import steering
    from objective import RunData
    from validation import free_run
    cal = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = load_vehicle_spec(os.path.join(cal, "templates", "vehicle_spec_fin_template.yaml"))
    truth = replace(initial_parameters(spec), fin_lift_slope_a=2.2, fin_lift_slope_b=3.6, cg_cb_offset_z=.02, net_buoyancy_z=0.0)
    n, rng = 400, np.random.default_rng(4)
    df = pd.DataFrame({"fin_rudder": np.repeat(rng.uniform(-.15, .15, n // 15 + 1), 15)[:n],
                       "fin_elevator": np.repeat(rng.uniform(-.08, .08, n // 15 + 1), 15)[:n], "rpm": np.full(n, 1400.0)})
    ctl, _ = steering.controls_from_frame(df, spec.vehicle.actuators)
    nu0 = np.array([1.3, 0, 0, 0, 0, 0.0])
    real = np.zeros((n, 6))
    real[0] = nu0
    run = RunData("own", np.zeros((n, 6)), np.zeros((n, 2)), real, nu0, .1, 10.0, orientation_quat=np.tile([0, 0, 0, 1.0], (n, 1)),
                  controls=ctl)
    euler, nu = free_run(truth, spec.vehicle, run, 0, n, full=True)[:2]
    rp = np.asarray(euler)[:, :2]
    assert np.abs(np.diff(rp, axis=0)).max() > 1e-3        # the vehicle's attitude really moves within a step

    def miss(vehicle):
        err = []
        for a in range(0, n - 50, 50):
            tr = TrajectoryInputs(nu0=nu[a], forces_torques=np.zeros((50, 6)), roll_pitch_series=rp[a:a + 50], control_series=ctl[a:a + 50])
            err.append(simulate_trajectory(truth, vehicle, SimulationConfig(dt=.1), tr).nu - nu[a:a + 50])
        return float(np.sqrt(np.mean(np.concatenate(err) ** 2)))
    held, linear = miss(spec.vehicle), miss(replace(spec.vehicle, attitude_hold="linear"))
    assert linear < 0.1 * held, (held, linear)


def test_the_mujoco_backends_teacher_forced_replay_refuses_linear():
    pytest.importorskip("mujoco")
    import mujoco_backend as mb
    spec = load_vehicle_spec(SPEC)
    p, tr = initial_parameters(spec), _trajectory(n=5)
    with pytest.raises(ValueError, match="attitude_hold"):   # refused before the model is touched
        mb.simulate_trajectory_mujoco(p, replace(spec.vehicle, attitude_hold="linear"), SimulationConfig(dt=0.1), tr, None, None,
                                      teacher_forced=True)
